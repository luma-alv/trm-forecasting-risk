"""Direct multi-horizon sequence models in PyTorch: MLP, 1-D CNN, LSTM and GRU.

One sample is one forecast origin t (a TRM observation). Everything in it is known at t:

- **Window:** the last ``window`` observations up to and including t, with three channels per
  observation s: the log return into s divided by the EWMA volatility known before s, its absolute
  value, and the log of that volatility.
- **Static:** a one-hot of the origin's weekday.
- **Target:** for every horizon h, the cumulative log return from t to t+h divided by
  ``vol_next[t] * sqrt(h)``, where ``vol_next[t]`` is the one-step EWMA volatility that uses
  returns up to and including t. Scaling by volatility puts calm and turbulent periods, and short
  and long horizons, on one scale (notebook 1_1).

The network outputs one value per horizon and quantile and is trained with the pinball loss; the
0.5 quantile is the point forecast. Horizons count observations, not calendar days. Nothing is
imputed: an origin without a complete window or complete targets is not a sample.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from utils.evaluation.diagnostics import ewma_variance

CHANNELS = ("scaled_return", "abs_scaled_return", "log_volatility")
ARCHITECTURES = ("mlp", "cnn1d", "lstm", "gru")
WEEKDAYS = 7


@dataclass(frozen=True)
class SequenceConfig:
    """Hyperparameters of one sequence model (see ``sequence`` in ``configs/base.json``)."""

    architecture: str
    window: int
    hidden_size: int
    horizons: tuple[int, ...]
    quantiles: tuple[float, ...]
    ewma_decay: float
    ewma_warmup: int
    dropout: float
    learning_rate: float
    batch_size: int
    max_epochs: int
    patience: int
    gradient_clip: float
    seed: int
    # exogenous change columns added as window channels, and the label of that feature set
    exogenous: tuple[str, ...] = ()
    feature_set: str = "trm_only"

    def __post_init__(self) -> None:
        if self.architecture not in ARCHITECTURES:
            raise ValueError(f"architecture must be one of {ARCHITECTURES}")
        if self.window < 1 or self.hidden_size < 1:
            raise ValueError("window and hidden_size must be positive")
        if not self.horizons or min(self.horizons) < 1:
            raise ValueError("horizons must be positive")
        if 0.5 not in self.quantiles or any(not 0 < q < 1 for q in self.quantiles):
            raise ValueError("quantiles must lie in (0, 1) and include 0.5")

    @classmethod
    def from_settings(
        cls,
        settings: Mapping,
        architecture: str,
        window: int,
        hidden_size: int,
        horizons: Sequence[int],
        exogenous: Sequence[str] = (),
        feature_set: str = "trm_only",
    ) -> SequenceConfig:
        """Build a config from the ``sequence`` section plus the grid values of one run."""
        return cls(
            architecture=architecture,
            window=int(window),
            hidden_size=int(hidden_size),
            horizons=tuple(int(h) for h in horizons),
            quantiles=tuple(float(q) for q in settings["quantiles"]),
            ewma_decay=float(settings["ewma_decay"]),
            ewma_warmup=int(settings["ewma_warmup"]),
            dropout=float(settings["dropout"]),
            learning_rate=float(settings["learning_rate"]),
            batch_size=int(settings["batch_size"]),
            max_epochs=int(settings["max_epochs"]),
            patience=int(settings["patience"]),
            gradient_clip=float(settings["gradient_clip"]),
            seed=int(settings["seed"]),
            exogenous=tuple(exogenous),
            feature_set=feature_set,
        )

    @property
    def name(self) -> str:
        base = f"{self.architecture}_w{self.window}_h{self.hidden_size}"
        return base if self.feature_set == "trm_only" else f"{base}_{self.feature_set}"

    @property
    def channels(self) -> tuple[str, ...]:
        """Window channels: the TRM channels, then the exogenous columns."""
        return CHANNELS + self.exogenous


def observation_features(levels: pd.Series, decay: float, warmup: int) -> pd.DataFrame:
    """Per-observation inputs known at that observation, aligned to ``levels``' index.

    Columns: the three window channels and ``vol_next``, the one-step EWMA volatility that uses
    returns up to and including the row. Rows before the EWMA warm-up are NaN.
    """
    values = pd.to_numeric(levels, errors="coerce")
    if values.isna().any() or (values <= 0).any():
        raise ValueError("levels must be positive and complete")
    returns = np.log(values).diff().iloc[1:]
    variance_before = ewma_variance(returns, decay, warmup)
    volatility_before = np.sqrt(variance_before)
    scaled = returns / volatility_before
    frame = pd.DataFrame(
        {
            "scaled_return": scaled,
            "abs_scaled_return": scaled.abs(),
            "log_volatility": np.log(volatility_before),
            "vol_next": np.sqrt(decay * variance_before + (1 - decay) * returns**2),
        }
    )
    return frame.reindex(values.index)


def build_windows(
    features: pd.DataFrame,
    positions: Sequence[int],
    window: int,
    channels: Sequence[str] = CHANNELS,
) -> np.ndarray:
    """Array (n, window, channels) of the rows ``position - window + 1 .. position``.

    A position whose window starts before the series or contains a missing value gets NaN; the
    caller drops it.
    """
    values = features[list(channels)].to_numpy(dtype=float)
    output = np.full((len(positions), window, len(channels)), np.nan)
    for row, position in enumerate(positions):
        start = position - window + 1
        if start >= 0:
            output[row] = values[start : position + 1]
    return output


def weekday_one_hot(dates: pd.DatetimeIndex) -> np.ndarray:
    """One column per weekday (Monday = 0)."""
    return np.eye(WEEKDAYS)[dates.day_of_week]


def scaled_targets(
    levels: pd.Series, vol_next: pd.Series, positions: Sequence[int], horizons: Sequence[int]
) -> np.ndarray:
    """Array (n, horizons) of cumulative log returns divided by ``vol_next * sqrt(h)``.

    A horizon that runs past the end of ``levels`` is NaN.
    """
    log_levels = np.log(levels.to_numpy(dtype=float))
    volatility = vol_next.to_numpy(dtype=float)
    output = np.full((len(positions), len(horizons)), np.nan)
    for row, position in enumerate(positions):
        for column, horizon in enumerate(horizons):
            target = position + horizon
            if target < len(log_levels):
                change = log_levels[target] - log_levels[position]
                output[row, column] = change / (volatility[position] * np.sqrt(horizon))
    return output


@dataclass
class FittedSequenceModel:
    """A trained network with the input scaling fitted on its training samples."""

    config: SequenceConfig
    network: object
    channel_mean: np.ndarray
    channel_std: np.ndarray
    history: pd.DataFrame = field(default_factory=pd.DataFrame)
    best_epoch: int = 0

    def predict(self, windows: np.ndarray, static: np.ndarray) -> np.ndarray:
        """Scaled quantile forecasts (n, horizons, quantiles), sorted along the quantile axis."""
        import torch

        x = torch.as_tensor((windows - self.channel_mean) / self.channel_std, dtype=torch.float32)
        s = torch.as_tensor(static, dtype=torch.float32)
        self.network.eval()
        with torch.no_grad():
            output = self.network(x, s).numpy()
        return np.sort(output, axis=-1)


def _build_network(config: SequenceConfig, static_size: int):
    """The torch module for ``config.architecture``; output shape (batch, horizons, quantiles)."""
    from torch import nn

    channels, hidden = len(config.channels), config.hidden_size
    outputs = len(config.horizons) * len(config.quantiles)

    def head(inputs: int) -> nn.Module:
        return nn.Sequential(
            nn.Linear(inputs, hidden),
            nn.ReLU(),
            nn.Dropout(config.dropout),
            nn.Linear(hidden, outputs),
        )

    class Network(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            if config.architecture == "mlp":
                self.encoder = nn.Sequential(
                    nn.Flatten(), nn.Linear(config.window * channels, hidden), nn.ReLU()
                )
                encoded = hidden
            elif config.architecture == "cnn1d":
                self.encoder = nn.Sequential(
                    nn.Conv1d(channels, hidden, kernel_size=3, padding=1),
                    nn.ReLU(),
                    nn.Conv1d(hidden, hidden, kernel_size=3, padding=1),
                    nn.ReLU(),
                )
                encoded = 2 * hidden  # mean over the window plus the last step
            else:
                recurrent = nn.LSTM if config.architecture == "lstm" else nn.GRU
                self.encoder = recurrent(channels, hidden, batch_first=True)
                encoded = hidden
            self.head = head(encoded + static_size)

        def forward(self, x, static):
            import torch

            if config.architecture == "mlp":
                encoded = self.encoder(x)
            elif config.architecture == "cnn1d":
                maps = self.encoder(x.transpose(1, 2))
                encoded = torch.cat([maps.mean(dim=2), maps[:, :, -1]], dim=1)
            else:
                sequence_output, _ = self.encoder(x)
                encoded = sequence_output[:, -1, :]
            output = self.head(torch.cat([encoded, static], dim=1))
            return output.view(-1, len(config.horizons), len(config.quantiles))

    return Network()


def pinball_loss_tensor(prediction, target, quantiles):
    """Mean pinball loss; ``prediction`` (n, h, q), ``target`` (n, h), ``quantiles`` (q,)."""
    error = target.unsqueeze(-1) - prediction
    return (error * (quantiles - (error < 0).float())).mean()


def fit_sequence_model(
    windows: np.ndarray,
    static: np.ndarray,
    targets: np.ndarray,
    fit_mask: np.ndarray,
    stop_mask: np.ndarray,
    config: SequenceConfig,
) -> FittedSequenceModel:
    """Train on ``fit_mask`` samples and early-stop on ``stop_mask`` samples.

    Input scaling (per channel) is fitted on the ``fit_mask`` samples only. The weights of the
    epoch with the lowest stopping loss are kept (course S02 early stopping). Samples must be
    complete; the caller drops windows or targets with NaN.
    """
    import torch

    if np.isnan(windows).any() or np.isnan(targets).any():
        raise ValueError("windows and targets must be complete")
    if not fit_mask.any() or not stop_mask.any():
        raise ValueError("both the fitting and the stopping sets need samples")
    if (fit_mask & stop_mask).any():
        raise ValueError("fitting and stopping samples must not overlap")
    torch.manual_seed(config.seed)
    np.random.seed(config.seed)
    mean = windows[fit_mask].mean(axis=(0, 1))
    std = windows[fit_mask].std(axis=(0, 1))
    std[std == 0] = 1.0
    scaled = (windows - mean) / std

    def tensors(mask):
        return (
            torch.as_tensor(scaled[mask], dtype=torch.float32),
            torch.as_tensor(static[mask], dtype=torch.float32),
            torch.as_tensor(targets[mask], dtype=torch.float32),
        )

    fit_x, fit_s, fit_y = tensors(fit_mask)
    stop_x, stop_s, stop_y = tensors(stop_mask)
    quantiles = torch.as_tensor(config.quantiles, dtype=torch.float32)
    network = _build_network(config, static.shape[1])
    optimizer = torch.optim.Adam(network.parameters(), lr=config.learning_rate)
    generator = torch.Generator().manual_seed(config.seed)
    best_loss, best_state, best_epoch, waited = np.inf, None, 0, 0
    history = []
    for epoch in range(1, config.max_epochs + 1):
        network.train()
        order = torch.randperm(len(fit_y), generator=generator)
        epoch_losses = []
        for start in range(0, len(order), config.batch_size):
            batch = order[start : start + config.batch_size]
            optimizer.zero_grad()
            loss = pinball_loss_tensor(network(fit_x[batch], fit_s[batch]), fit_y[batch], quantiles)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(network.parameters(), config.gradient_clip)
            optimizer.step()
            epoch_losses.append(float(loss.detach()) * len(batch))
        network.eval()
        with torch.no_grad():
            stop_loss = float(pinball_loss_tensor(network(stop_x, stop_s), stop_y, quantiles))
        history.append(
            {"epoch": epoch, "fit_loss": sum(epoch_losses) / len(fit_y), "stop_loss": stop_loss}
        )
        if stop_loss < best_loss:
            best_loss, best_state, best_epoch, waited = (
                stop_loss,
                copy.deepcopy(network.state_dict()),
                epoch,
                0,
            )
        else:
            waited += 1
            if waited >= config.patience:
                break
    network.load_state_dict(best_state)
    return FittedSequenceModel(
        config=config,
        network=network,
        channel_mean=mean,
        channel_std=std,
        history=pd.DataFrame(history),
        best_epoch=best_epoch,
    )

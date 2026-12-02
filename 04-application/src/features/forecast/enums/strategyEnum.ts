export const STRATEGY_ENUM = {
  day_1: 'Liquidar el próximo día hábil',
  split: 'Fraccionar el monto',
  wait: 'Esperar al último día',
  forward: 'Forward (cobertura)',
  target: 'Orden a precio objetivo',
} as const;

export type StrategyType = keyof typeof STRATEGY_ENUM;

export const STRATEGY_ENUM_OPTIONS = Object.entries(STRATEGY_ENUM).map(([value, label]) => ({
  value: value as StrategyType,
  label,
}));

export const getStrategyLabel = (value: string): string => {
  return STRATEGY_ENUM_OPTIONS.find((option) => option.value === value)?.label ?? (value || '-');
};

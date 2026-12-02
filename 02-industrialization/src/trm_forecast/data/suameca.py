"""Daily series from BanRep's SUAMECA REST service (``consultaInformacionSerie?idSerie=<id>``).

The service returns a list with one object whose ``data`` holds ``[epoch_ms, value]`` pairs
stamped at midnight in Bogota; each pair becomes one observation date. No key is needed. Nothing
is filled: a malformed payload, a timestamp that is not a Bogota midnight or a repeated date
raises. The parsing is the one of ``01-experimentation/utils/data/suameca.load_suameca_json``.

The server sends its own certificate and the root, but not the intermediate (GeoTrust EV RSA CA
G2). Windows fetches missing intermediates on its own; OpenSSL (the Docker image) does not, so
the intermediate is added to the default trust store here. Verification stays on.
"""

from __future__ import annotations

import json
import ssl
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

from .validation import DataValidationError, DuplicateDateError

BOGOTA = "America/Bogota"

# public DigiCert intermediate that signs suameca.banrep.gov.co (valid until 2030-07-02);
# SHA-256 fingerprint checked against the Windows certificate store on 2026-12-02
SUAMECA_INTERMEDIATE_PEM = """\n-----BEGIN CERTIFICATE-----
MIIFPDCCBCSgAwIBAgIQDWASYsinchpuqwNh5WGVgDANBgkqhkiG9w0BAQsFADBhMQswCQYDVQQG
EwJVUzEVMBMGA1UEChMMRGlnaUNlcnQgSW5jMRkwFwYDVQQLExB3d3cuZGlnaWNlcnQuY29tMSAw
HgYDVQQDExdEaWdpQ2VydCBHbG9iYWwgUm9vdCBHMjAeFw0yMDA3MDIxMjQyNTdaFw0zMDA3MDIx
MjQyNTdaMEQxCzAJBgNVBAYTAlVTMRUwEwYDVQQKEwxEaWdpQ2VydCBJbmMxHjAcBgNVBAMTFUdl
b1RydXN0IEVWIFJTQSBDQSBHMjCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBANDSvFMM
GIOID2N+rpyaGTPfyItp3atCyimRJCPtAakU984EB19Zugrb82ui0iy0zLKMDrOuN+KuH6jF4F4Z
CoHjN7tFdMtSsCUAbrpFVO/5BLY+VTIg7YUN5LwRHUb2QVSGwKyIeYS+SqPV8mzTMkG9GnWjG1IQ
T0F1+Xu7+uAGRFVnIdYCSBgl7iG4qOWZjcPKnW+3OJROdZtwGE39E7WoasoW8Nvpu5FFp2WIsvY6
B/0whr3w+xKeBYb2WNKI1ZXvk4y+AmUaBdRTY0HPBZ4+6Ipcq2Rl+QLQXQuGXH95YujYNYpbnV7A
SU5/dVmqVPY0LHnp2sNKIN65/n+DbcsCAwEAAaOCAgswggIHMB0GA1UdDgQWBBQo0s/uCYR13bWy
tb881aDGc4hdHzAfBgNVHSMEGDAWgBROIlQgGJXm427mD/r6uRLtBhePOTAOBgNVHQ8BAf8EBAMC
AYYwHQYDVR0lBBYwFAYIKwYBBQUHAwEGCCsGAQUFBwMCMBIGA1UdEwEB/wQIMAYBAf8CAQAwNAYI
KwYBBQUHAQEEKDAmMCQGCCsGAQUFBzABhhhodHRwOi8vb2NzcC5kaWdpY2VydC5jb20wewYDVR0f
BHQwcjA3oDWgM4YxaHR0cDovL2NybDMuZGlnaWNlcnQuY29tL0RpZ2lDZXJ0R2xvYmFsUm9vdEcy
LmNybDA3oDWgM4YxaHR0cDovL2NybDQuZGlnaWNlcnQuY29tL0RpZ2lDZXJ0R2xvYmFsUm9vdEcy
LmNybDCBzgYDVR0gBIHGMIHDMIHABgRVHSAAMIG3MCgGCCsGAQUFBwIBFhxodHRwczovL3d3dy5k
aWdpY2VydC5jb20vQ1BTMIGKBggrBgEFBQcCAjB+DHxBbnkgdXNlIG9mIHRoaXMgQ2VydGlmaWNh
dGUgY29uc3RpdHV0ZXMgYWNjZXB0YW5jZSBvZiB0aGUgUmVseWluZyBQYXJ0eSBBZ3JlZW1lbnQg
bG9jYXRlZCBhdCBodHRwczovL3d3dy5kaWdpY2VydC5jb20vcnBhLXVhMA0GCSqGSIb3DQEBCwUA
A4IBAQBVbQs8KD6qRnOf/dtOHNAyieoRcA1Zk3lGMLwqNfuLpTb9gDQFpvxGN/3X7i0mAEtRhN/r
9fDv8oiVLn6gfpm0UUN47vFJCzf5dqkV/N7LkMTqlhDA0Ve/GBJ3A2E5yFT7TgAGN4wJ9cCZrKbq
KHVURatwJ+T58jmhbvtEM7t2ucB7u+Dmu4KoOTEx8LR8+qn8OyLh1VLq75vzDTsnhTN53AgPdMVF
k6F8sjT2P2xbvAb0kAlyAtldAtpGvBzXhacmRs7rTqz/oTDwYZLkrm+qEltdmGwUOWvFPjwucH6t
S+gQgiUYiNJqijzI1jr8TZ01VGOSTW7rRUKgkN5WJqDA
-----END CERTIFICATE-----
"""


def parse_suameca_series(payload: bytes | str) -> pd.Series:
    """Observed values indexed by date, from a SUAMECA REST payload."""
    series = json.loads(payload)
    if not isinstance(series, list) or len(series) != 1 or "data" not in series[0]:
        raise DataValidationError("the payload is not a single SUAMECA series")
    points = series[0]["data"]
    if not points:
        raise DataValidationError("the SUAMECA series has no data points")
    local = pd.to_datetime([point[0] for point in points], unit="ms", utc=True).tz_convert(BOGOTA)
    if (local.hour != 0).any() or (local.minute != 0).any():
        raise DataValidationError("SUAMECA timestamps that are not Bogota midnights")
    dates = local.tz_localize(None).normalize()
    if dates.duplicated().any():
        raise DuplicateDateError("duplicate dates in the SUAMECA series")
    return pd.Series([float(point[1]) for point in points], index=dates).sort_index()


def fetch_suameca_payload(endpoint: str, series_id: int, timeout_seconds: float) -> bytes:
    """Raw SUAMECA REST payload of one series, as returned (kept in raw/ by the pipeline)."""
    url = f"{endpoint}?{urlencode({'idSerie': series_id})}"
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "trm-forecasting-risk/0.1"}
    )
    context = ssl.create_default_context()
    context.load_verify_locations(cadata=SUAMECA_INTERMEDIATE_PEM)
    with urlopen(request, timeout=timeout_seconds, context=context) as response:  # nosec B310: fixed BanRep endpoint
        return response.read()


def download_suameca_series(endpoint: str, series_id: int, timeout_seconds: float) -> pd.Series:
    """Download and parse one SUAMECA series."""
    return parse_suameca_series(fetch_suameca_payload(endpoint, series_id, timeout_seconds))

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from odcs_sdk import (  # noqa: E402
    ContinuityBridge,
    OdcsApiError,
    OdcsClient,
    __standard__,
    __version__,
)
from odcs_sdk import cli  # noqa: E402


def test_sdk_metadata_and_bridge():
    assert __version__ == "2.0.0"
    assert __standard__ == "ODCS-2.0.0"

    bridge = ContinuityBridge("test-node")
    receipt = bridge.dispatch_intent("commit", {"epoch": 1})
    assert receipt["status"] == "COMMITTED_MERKLE_WAL"
    assert bridge.status()["merkle_height"] == 1


def test_offline_to_online_convergence():
    bridge = ContinuityBridge("offline-node")
    bridge.simulate_mode("SEVERED_OFFLINE")
    r1 = bridge.dispatch_intent("edit", {"doc": "a"})
    assert r1["status"] == "STAGED_OFFLINE_WAL"
    conv = bridge.simulate_mode("OPTIMAL_ONLINE")
    assert conv["status"] == "CONVERGED"
    assert conv["drained_receipts"] == 1


def test_odcs_client_init():
    client = OdcsClient(api_key="odcs_test_1234", base_url="https://server.odcs.in/")
    assert client.base_url == "https://server.odcs.in"
    assert client.api_key == "odcs_test_1234"
    err = OdcsApiError("bad", 400)
    assert err.status_code == 400


def test_cli_seal(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["odcs", "seal", '{"intent":"ok"}', "--namespace", "prod"])
    rc = cli.main()
    assert rc == 0
    out = capsys.readouterr().out
    assert '"seal_hash":' in out

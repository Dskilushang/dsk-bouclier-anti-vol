import socket
from unittest.mock import patch

import app as application


def _dns_info(address):
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))


def test_rejects_loopback_ip():
    assert not application._is_safe_connect_target("https://127.0.0.1/hook")


def test_rejects_private_ipv4():
    assert not application._is_safe_connect_target("https://10.0.0.5/hook")


def test_rejects_private_ipv6():
    assert not application._is_safe_connect_target("https://[fd00::1]/hook")


def test_rejects_hostname_resolving_to_private_address():
    with patch.object(application.socket, "getaddrinfo", return_value=[_dns_info("192.168.1.10")]):
        assert not application._is_safe_connect_target("https://hooks.example.test")


def test_rejects_hostname_with_mixed_public_and_private_addresses():
    with patch.object(
        application.socket,
        "getaddrinfo",
        return_value=[_dns_info("8.8.8.8"), _dns_info("10.0.0.2")],
    ):
        assert not application._is_safe_connect_target("https://hooks.example.test")


def test_accepts_hostname_resolving_only_to_global_address():
    with patch.object(application.socket, "getaddrinfo", return_value=[_dns_info("8.8.8.8")]):
        assert application._is_safe_connect_target("https://hooks.example.test")


def test_rejects_dns_resolution_failure():
    with patch.object(application.socket, "getaddrinfo", side_effect=socket.gaierror("no DNS")):
        assert not application._is_safe_connect_target("https://missing.example.test")


def test_rejects_credentials_in_webhook_url():
    assert not application._is_safe_connect_target("https://user:pass@hooks.example.test")

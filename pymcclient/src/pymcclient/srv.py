"""Minecraft SRV record resolution."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import random
import socket
import struct

from pymcclient.protocol.constants import DEFAULT_SERVER_PORT


@dataclass(frozen=True, slots=True)
class MinecraftServerAddress:
    host: str
    port: int
    connect_host: str
    connect_port: int
    srv_record: tuple[str, int] | None = None


def resolve_minecraft_address(
    host: str,
    port: int = DEFAULT_SERVER_PORT,
    *,
    use_srv: bool = True,
    timeout: float = 1.0,
) -> MinecraftServerAddress:
    """Resolve a Minecraft server address, following SRV records when appropriate."""

    if not use_srv or port != DEFAULT_SERVER_PORT or not _should_query_srv(host):
        return MinecraftServerAddress(host, port, host, port)
    srv_record = lookup_minecraft_srv(host, timeout=timeout)
    if srv_record is None:
        return MinecraftServerAddress(host, port, host, port)
    srv_host, srv_port = srv_record
    return MinecraftServerAddress(host, port, srv_host, srv_port, srv_record)


def lookup_minecraft_srv(host: str, *, timeout: float = 1.0) -> tuple[str, int] | None:
    """Return the preferred `_minecraft._tcp` SRV target for a host."""

    query_name = f"_minecraft._tcp.{host.rstrip('.')}"
    response = _dns_query(query_name, 33, timeout=timeout)
    records = []
    offset = 12
    qdcount, ancount = struct.unpack(">HH", response[4:8])
    for _ in range(qdcount):
        _name, offset = _read_dns_name(response, offset)
        offset += 4
    for _ in range(ancount):
        _name, offset = _read_dns_name(response, offset)
        record_type, _record_class, _ttl, rdlength = struct.unpack(">HHIH", response[offset : offset + 10])
        offset += 10
        rdata_start = offset
        offset += rdlength
        if record_type != 33 or rdlength < 7:
            continue
        priority, weight, port = struct.unpack(">HHH", response[rdata_start : rdata_start + 6])
        target, _target_offset = _read_dns_name(response, rdata_start + 6)
        if target != ".":
            records.append((priority, weight, target.rstrip("."), port))
    if not records:
        return None
    lowest_priority = min(record[0] for record in records)
    candidates = [record for record in records if record[0] == lowest_priority]
    total_weight = sum(record[1] for record in candidates)
    if total_weight > 0:
        choice = random.randint(1, total_weight)
        upto = 0
        for _priority, weight, target, port in candidates:
            upto += weight
            if choice <= upto:
                return target, port
    _priority, _weight, target, port = candidates[0]
    return target, port


def _dns_query(name: str, qtype: int, *, timeout: float) -> bytes:
    nameserver = _system_nameserver()
    query_id = random.randint(0, 0xFFFF)
    header = struct.pack(">HHHHHH", query_id, 0x0100, 1, 0, 0, 0)
    question = _encode_dns_name(name) + struct.pack(">HH", qtype, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(header + question, (nameserver, 53))
        response, _addr = sock.recvfrom(4096)
    if len(response) < 12 or response[:2] != struct.pack(">H", query_id):
        raise OSError("Invalid DNS response")
    rcode = response[3] & 0x0F
    if rcode != 0:
        return response[:12]
    return response


def _system_nameserver() -> str:
    try:
        with open("/etc/resolv.conf", encoding="utf-8") as resolv:
            for line in resolv:
                parts = line.split()
                if len(parts) >= 2 and parts[0] == "nameserver":
                    return parts[1]
    except OSError:
        pass
    return "1.1.1.1"


def _should_query_srv(host: str) -> bool:
    if host in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return True


def _encode_dns_name(name: str) -> bytes:
    encoded = bytearray()
    for label in name.rstrip(".").split("."):
        raw = label.encode("idna")
        if len(raw) > 63:
            raise ValueError("DNS label too long")
        encoded.append(len(raw))
        encoded.extend(raw)
    encoded.append(0)
    return bytes(encoded)


def _read_dns_name(data: bytes, offset: int) -> tuple[str, int]:
    labels = []
    original_offset = offset
    jumped = False
    seen = set()
    while True:
        if offset >= len(data):
            raise OSError("Truncated DNS name")
        length = data[offset]
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                raise OSError("Truncated DNS pointer")
            pointer = ((length & 0x3F) << 8) | data[offset + 1]
            if pointer in seen:
                raise OSError("DNS pointer loop")
            seen.add(pointer)
            if not jumped:
                original_offset = offset + 2
                jumped = True
            offset = pointer
            continue
        offset += 1
        if length == 0:
            return ".".join(labels) + ("." if labels else "."), original_offset if jumped else offset
        labels.append(data[offset : offset + length].decode("idna"))
        offset += length

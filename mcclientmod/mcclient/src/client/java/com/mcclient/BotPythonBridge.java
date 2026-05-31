package com.mcclient;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;

public class BotPythonBridge {
    private static final int MAX_PENDING_COMMANDS = 256;
    private static final String STOP_WRITER = "\u0000";

    private static final String SCRIPT = String.join("", """
        import ctypes, dataclasses, hashlib, heapq, importlib.util, json, math, os, shlex, sys, threading, time, traceback, uuid
        game_dir_for_import = sys.argv[4] if len(sys.argv) > 4 else os.getcwd()
        candidates = []
        if os.environ.get("MCCLIENT_PYMCCLIENT_SRC"):
            candidates.append(os.environ["MCCLIENT_PYMCCLIENT_SRC"])
        for root in (game_dir_for_import, os.getcwd()):
            root = os.path.abspath(root)
            for _ in range(8):
                candidates.append(os.path.join(root, "pymcclient", "src"))
                parent = os.path.dirname(root)
                if parent == root:
                    break
                root = parent
        candidates.append(os.path.expanduser("~/mccl/pymcclient/src"))
        candidates.append(os.path.expanduser("~/pymcclient/src"))
        for candidate in candidates:
            candidate = os.path.abspath(candidate)
            if os.path.isdir(os.path.join(candidate, "pymcclient")) and candidate not in sys.path:
                sys.path.insert(0, candidate)
                break
        try:
            from pymcclient import MinecraftClient
            from pymcclient.combat import CombatController
            from pymcclient.items import ITEM_IDS_1_21_11, select_hotbar_item_id
            from pymcclient.nbt import NBTParseError, parse_nbt
            from pymcclient.protocol.types import BufferReader, ProtocolError, encode_varint
        except ModuleNotFoundError as ex:
            if getattr(ex, "name", None) == "pymcclient":
                print("pymcclient import failed; searched: " + ", ".join(os.path.abspath(path) for path in candidates), flush=True)
            raise

        host = sys.argv[1]
        port = int(sys.argv[2])
        username = sys.argv[3]
        game_dir = sys.argv[4] if len(sys.argv) > 4 else os.getcwd()
        functions_root = os.path.abspath(os.path.join(game_dir, "config", "mcclient", "functions"))
        client = MinecraftClient(host, port)
        combat_controller = CombatController(client)
        lock = threading.RLock()
        running = True
        path_cache = {"target": None, "path": [], "time": 0.0}
        entities = {}
        entity_meta = {}
        player_names_by_uuid = {}
        player_uuid_history = {}
        container = {"window_id": None, "state_id": 0, "type": None, "slots": {}}
        follow_target = {"target": None, "stop": 3.0}
        follow_entity_target = {"entity_id": None, "stop": 3.0, "missing_since": 0.0}
        fly_target = {"target": None}
        debug = {"enabled": False, "last": 0.0}
        agent_debug = {
            "last_movement": 0.0, "last_follow": 0.0, "last_physics": 0.0,
            "last_cpvp": 0.0, "last_crystal": 0.0, "entity_update": {}
        }
        function_state = {"running": False, "stop": False, "name": "", "finish": None, "finish_called": False, "thread_id": None}
        cpvp_state = {
            "enabled": False, "mode": "cpvp", "ignore_names": set(), "ignore_uuids": set(), "target_id": None,
            "last_break": 0.0, "last_place": 0.0, "last_crystal_place": 0.0, "last_melee": 0.0, "last_log": 0.0,
            "warned_items": set(), "anchor_state": 0, "anchor_pos": None, "anchor_shield": None,
            "anchor_wait": 0, "anchor_detonate_attempts": 0, "anchor_confirm_wait": 0, "aggressive": False, "last_placed_crystal": None,
            "start_time": 0.0, "pve_chase": {}, "temporarily_rejected_targets": {},
            "last_reject_counts": {}, "last_reject_samples": {}, "last_runtime_clear": 0.0, "item_ids": {},
            "crystal_base_cache": {}, "anchor_pos_cache": {}, "recent_crystal_bases": [], "anchor_opening_attempted": False,
        }
        physics = {
            "vy": 0.0, "on_ground": True, "blocked_ticks": 0, "no_progress_ticks": 0, "allow_fly": False,
            "enabled": True,
            "progress_key": None, "progress_distance": None, "progress_time": 0.0
        }
        sync_state = {"pause_until": 0.0, "last_pos": None, "last_message": 0.0, "awaiting_play_position": False}
        MAX_SAFE_FOLLOW_DISTANCE = 500.0
        MAX_SAFE_VERTICAL_DELTA = 256.0
        DEFAULT_WALK_SPEED = 0.20
        DEFAULT_FLY_SPEED = 0.32
        movement_settings = {"walk_speed": DEFAULT_WALK_SPEED, "fly_speed": DEFAULT_FLY_SPEED}
        MAX_TURN_DEGREES_PER_TICK = 30.0
        MAX_MOVE_HORIZONTAL = 0.36
        MAX_MOVE_VERTICAL = 0.60

        def emit(event, **data):
            data["event"] = event
            print(json.dumps(data, ensure_ascii=False), flush=True)

        def agent_debug_log(hypothesis_id, location, message, data=None):
            if os.environ.get("MCCLIENT_AGENT_DEBUG") != "1":
                return
            try:
                payload = {
                    "sessionId": "830626",
                    "runId": "pre-fix",
                    "hypothesisId": hypothesis_id,
                    "location": location,
                    "message": message,
                    "data": data or {},
                    "timestamp": int(time.time() * 1000),
                }
                os.makedirs("/Users/wuzhixiang/mccl/.cursor", exist_ok=True)
                with open("/Users/wuzhixiang/mccl/.cursor/debug-830626.log", "a", encoding="utf-8") as fp:
                    fp.write(json.dumps(payload, ensure_ascii=False) + "\\n")
            except Exception:
                pass

        def cursor_debug_safe(value):
            if isinstance(value, dict):
                return {str(k): cursor_debug_safe(v) for k, v in value.items()}
            if isinstance(value, (list, tuple, set)):
                return [cursor_debug_safe(v) for v in value]
            if isinstance(value, (str, int, float, bool)) or value is None:
                return value
            return repr(value)

        def cursor_debug_log(hypothesis_id, location, message, data=None):
            try:
                payload = {
                    "sessionId": "b8d07d",
                    "runId": "pre-fix",
                    "hypothesisId": hypothesis_id,
                    "location": location,
                    "message": message,
                    "data": cursor_debug_safe(data or {}),
                    "timestamp": int(time.time() * 1000),
                }
                os.makedirs("/Users/wuzhixiang/mccl/.cursor", exist_ok=True)
                with open("/Users/wuzhixiang/mccl/.cursor/debug-b8d07d.log", "a", encoding="utf-8") as fp:
                    fp.write(json.dumps(payload, ensure_ascii=False) + "\\n")
            except Exception:
                pass

        def text_from_bytes(data):
            try:
                decoded = data.decode("utf-8", errors="ignore")
            except Exception:
                return ""
            decoded = decoded.replace("\\x00", " ").strip()
            return decoded if decoded else ""

        def readable_packet_value(value, depth=0):
            if depth > 2:
                return ""
            if value is None:
                return ""
            if isinstance(value, (str, int, float, bool)):
                return str(value)
            if isinstance(value, bytes):
                return text_from_bytes(value)
            if dataclasses.is_dataclass(value):
                try:
                    parts = []
                    for field in dataclasses.fields(value):
                        text = readable_packet_value(getattr(value, field.name), depth + 1)
                        if text:
                            parts.append(f"{field.name}={text}")
                    return " ".join(parts)
                except Exception:
                    return str(value)
            if isinstance(value, dict):
                return " ".join(readable_packet_value(v, depth + 1) for v in value.values())
            if isinstance(value, (list, tuple)):
                return " ".join(readable_packet_value(v, depth + 1) for v in value)
            return str(value)

        def handle_log_packet(source):
            def handler(packet):
                text = readable_packet_value(packet).strip()
                if text:
                    emit("bot_log", source=source, text=text[:800])
            return handler

        def movement_origin():
            return getattr(client, "server_position", None) or client.position

        def state():
            pos = movement_origin() or (0.0, 0.0, 0.0)
            yaw, pitch = client.rotation
            return {"x": pos[0], "y": pos[1], "z": pos[2], "yaw": yaw, "pitch": pitch,
                    "predicted_pos": client.position,
                    "server_pos": getattr(client, "server_position", None),
                    "health": client.health if client.health is not None else 20.0,
                    "slot": client.selected_hotbar_slot,
                    "physics_enabled": bool(physics.get("enabled", True)),
                    "on_ground": bool(physics["on_ground"])}

        def look_angles_to(tx, ty, tz):
            pos = client.position or (0.0, 0.0, 0.0)
            dx = tx - pos[0]
            dy = ty - (pos[1] + 1.62)
            dz = tz - pos[2]
            horizontal = max(0.001, math.sqrt(dx * dx + dz * dz))
            yaw = math.degrees(math.atan2(dz, dx)) - 90.0
            pitch = -math.degrees(math.atan2(dy, horizontal))
            return yaw, max(-90.0, min(90.0, pitch))

        def look_at(tx, ty, tz):
            yaw, pitch = look_angles_to(tx, ty, tz)
            client.look(yaw, pitch)

        def wrap_degrees(value):
            return (float(value) + 180.0) % 360.0 - 180.0

        def approach_angle(current, target, max_delta):
            delta = wrap_degrees(target - current)
            if abs(delta) <= max_delta:
                return target
            return current + max_delta * (1.0 if delta > 0.0 else -1.0)

        def view_direction(yaw, pitch):
            yaw_rad = math.radians(yaw)
            pitch_rad = math.radians(pitch)
            horizontal = math.cos(pitch_rad)
            return (
                -math.sin(yaw_rad) * horizontal,
                -math.sin(pitch_rad),
                math.cos(yaw_rad) * horizontal,
            )

        def ray_aim(max_range=5.0, step=0.1):
            pos = client.position
            if pos is None:
                return None
            yaw, pitch = client.rotation
            dx, dy, dz = view_direction(yaw, pitch)
            eye = (pos[0], pos[1] + 1.62, pos[2])
            max_range = max(0.1, float(max_range))
            step = max(0.02, min(0.5, float(step)))
            best_entity = None
            best_entity_dist = max_range + 1.0
            for entity_id, epos in list(entities.items()):
                ex, ey, ez = float(epos[0]), float(epos[1]) + 1.0, float(epos[2])
                vx, vy, vz = ex - eye[0], ey - eye[1], ez - eye[2]
                along = vx * dx + vy * dy + vz * dz
                if along < 0.0 or along > max_range:
                    continue
                closest_x = eye[0] + dx * along
                closest_y = eye[1] + dy * along
                closest_z = eye[2] + dz * along
                off_sq = (ex - closest_x) ** 2 + (ey - closest_y) ** 2 + (ez - closest_z) ** 2
                if off_sq <= 0.75 * 0.75 and along < best_entity_dist:
                    best_entity_dist = along
                    best_entity = {
                        "type": "entity",
                        "entity_id": int(entity_id),
                        "position": (float(epos[0]), float(epos[1]), float(epos[2])),
                        "distance": float(along),
                    }
            travelled = 0.0
            last_block = None
            while travelled <= max_range:
                x = eye[0] + dx * travelled
                y = eye[1] + dy * travelled
                z = eye[2] + dz * travelled
                block = (math.floor(x), math.floor(y), math.floor(z))
                if block != last_block:
                    last_block = block
                    name = block_name(*block)
                    if name is not None and not is_passable_name(name):
                        block_hit = {
                            "type": "block",
                            "x": int(block[0]),
                            "y": int(block[1]),
                            "z": int(block[2]),
                            "name": name,
                            "distance": float(travelled),
                        }
                        if best_entity is not None and best_entity_dist <= travelled:
                            return best_entity
                        return block_hit
                travelled += step
            return best_entity

        def should_log_entity_update(entity_id, packet_name, force=False):
            meta = entity_meta.get(int(entity_id), {})
            if not (meta.get("entity_type") == 155 or str(meta.get("name", "") or "").strip()):
                return False
            if force:
                return True
            now = time.time()
            key = f"{int(entity_id)}:{packet_name}"
            last = agent_debug["entity_update"].get(key, 0.0)
            if now - last < 0.5:
                return False
            agent_debug["entity_update"][key] = now
            return True

        def log_entity_update(entity_id, packet, before, after, raw_delta=None, force=False):
            packet_name = type(packet).__name__
            if not should_log_entity_update(entity_id, packet_name, force=force):
                return
            meta = entity_meta.get(int(entity_id), {})
            #region agent log
            agent_debug_log("H17,H18,H19", "BotPythonBridge.py:update_entity", "player entity position packet observed", {
                "packet": packet_name,
                "entity": entity_debug_info(entity_id) if "entity_debug_info" in globals() else {
                    "entity_id": int(entity_id),
                    "position": entities.get(int(entity_id)),
                    "entity_type": meta.get("entity_type"),
                    "name": meta.get("name", ""),
                    "uuid": meta.get("uuid", ""),
                },
                "before": before,
                "after": after,
                "raw_delta": raw_delta,
                "client_pos": client.position,
            })
            #endregion

        def offline_player_uuid(name):
            raw = ("OfflinePlayer:" + str(name)).encode("utf-8")
            digest = bytearray(hashlib.md5(raw).digest())
            digest[6] = (digest[6] & 0x0F) | 0x30
            digest[8] = (digest[8] & 0x3F) | 0x80
            return str(uuid.UUID(bytes=bytes(digest)))

        def refresh_ignore_uuids():
            ignore = cpvp_state.get("ignore_names", set())
            if not ignore:
                return
            ignore_uuids = cpvp_state.setdefault("ignore_uuids", set())
            for player_uuid, player_name in list(player_names_by_uuid.items()):
                if str(player_name or "").lower() in ignore:
                    ignore_uuids.add(str(player_uuid))
            try:
                combat_controller.options.ignored_uuids = set(ignore_uuids)
            except Exception:
                pass

        def remember_player_name(player_uuid, player_name):
            uuid_text = str(player_uuid or "")
            if not uuid_text or not player_name:
                return
            name_text = str(player_name)
            player_names_by_uuid[uuid_text] = name_text
            history = player_uuid_history.get(uuid_text)
            if history is not None:
                history["name"] = name_text
                history["name_time"] = time.time()

        def prune_player_uuid_history(now=None, max_age=None):
            now = time.time() if now is None else float(now)
            max_age = PLAYER_UUID_HISTORY_TTL_SECONDS if max_age is None else float(max_age)
            for player_uuid, history in list(player_uuid_history.items()):
                seen_at = float(history.get("time") or 0.0)
                if seen_at <= 0.0 or now - seen_at > max_age:
                    player_uuid_history.pop(player_uuid, None)

        def remember_player_position(entity_id):
            meta = entity_meta.get(int(entity_id), {})
            object_uuid = str(meta.get("uuid", "") or "")
            pos = entities.get(int(entity_id))
            if meta.get("entity_type") == 155 and object_uuid and pos is not None:
                player_uuid_history[object_uuid] = {
                    "entity_id": int(entity_id),
                    "pos": list(pos),
                    "name": meta.get("name", ""),
                    "time": time.time(),
                }

        def decode_entity_position_sync_payload(payload):
            def read_payload(read_entity_id):
                reader = BufferReader(payload)
                entity_id = read_entity_id(reader)
                if reader.remaining() != 57:
                    raise ProtocolError("unexpected sync_entity_position payload size")
                pos = [reader.read_f64(), reader.read_f64(), reader.read_f64()]
                velocity = [reader.read_f64(), reader.read_f64(), reader.read_f64()]
                yaw = reader.read_f32()
                pitch = reader.read_f32()
                on_ground = reader.read_bool()
                if reader.remaining() != 0:
                    raise ProtocolError("trailing sync_entity_position bytes")
                return int(entity_id), pos, velocity, yaw, pitch, on_ground
            try:
                return read_payload(lambda reader: reader.read_varint())
            except Exception:
                return read_payload(lambda reader: reader.read_i32())

        def update_entity(packet):
            name = type(packet).__name__
            if name == "SpawnEntity":
                entity_id = int(packet.entity_id)
                object_uuid = str(getattr(packet, "object_uuid", "") or "")
                spawn_pos = [float(packet.x), float(packet.y), float(packet.z)]
                previous_uuid_state = player_uuid_history.get(object_uuid) if object_uuid else None
                entities[entity_id] = spawn_pos
                meta = entity_meta.setdefault(entity_id, {})
                now_seen = time.time()
                meta.setdefault("first_seen", now_seen)
                meta["last_position_update"] = now_seen
                meta["uuid"] = object_uuid
                meta["entity_type"] = int(getattr(packet, "entity_type", -1))
                meta["name"] = player_names_by_uuid.get(object_uuid, meta.get("name", ""))
                if meta["entity_type"] == 155:
                    meta["type_name"] = "minecraft:player"
                elif meta["entity_type"] == 45:
                    meta["type_name"] = "minecraft:end_crystal"
                if meta.get("entity_type") == 155 or object_uuid in player_names_by_uuid:
                    #region agent log
                    cursor_debug_log("H6,H7,H8", "BotPythonBridge.py:update_entity", "player/known uuid spawn tracked", {
                        "entity": entity_debug_info(entity_id),
                        "raw_entity_type": meta.get("entity_type"),
                        "type_name": meta.get("type_name", ""),
                        "known_name": player_names_by_uuid.get(object_uuid, ""),
                        "known_player_names": dict(list(player_names_by_uuid.items())[:16]),
                        "client_position": client.position,
                        "cpvp_enabled": cpvp_state.get("enabled"),
                    })
                    #endregion
                if cpvp_state.get("enabled"):
                    #region agent log
                    cursor_debug_log("H1,H3,H5", "BotPythonBridge.py:update_entity", "spawn entity while CPVP enabled", {
                        "entity": entity_debug_info(entity_id),
                        "raw_entity_type": meta.get("entity_type"),
                        "type_name": meta.get("type_name", ""),
                        "is_player_like": cpvp_target_is_player(entity_id) if "cpvp_target_is_player" in globals() else None,
                        "is_ignored": is_ignored_cpvp_target(entity_id) if "is_ignored_cpvp_target" in globals() else None,
                        "client_position": client.position,
                        "ignore_names": sorted(cpvp_state.get("ignore_names", set())),
                        "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                    })
                    #endregion
                    target_id = cpvp_state.get("target_id")
                    target_pos = entities.get(int(target_id)) if target_id is not None else None
                    player_pos = client.position
                    target_distance = None
                    player_distance = None
                    if target_pos is not None:
                        target_distance = math.sqrt((spawn_pos[0] - target_pos[0]) ** 2 + (spawn_pos[1] - target_pos[1]) ** 2 + (spawn_pos[2] - target_pos[2]) ** 2)
                    if player_pos is not None:
                        player_distance = math.sqrt((spawn_pos[0] - player_pos[0]) ** 2 + (spawn_pos[1] - player_pos[1]) ** 2 + (spawn_pos[2] - player_pos[2]) ** 2)
                    #region agent log
                    agent_debug_log("H35,H36", "BotPythonBridge.py:update_entity", "entity spawned while cpvp enabled", {
                        "entity": entity_debug_info(entity_id),
                        "target_id": target_id,
                        "target_distance": target_distance,
                        "player_distance": player_distance,
                        "selected_slot": client.selected_hotbar_slot,
                        "selected_item": selected_item_snapshot(),
                    })
                    #endregion
                if meta.get("entity_type") == 155 and object_uuid:
                    player_uuid_history[object_uuid] = {"entity_id": entity_id, "pos": list(spawn_pos), "name": meta.get("name", ""), "time": now_seen}
                    if previous_uuid_state is not None:
                        old_pos = previous_uuid_state.get("pos")
                        if old_pos is not None:
                            jump_distance = math.sqrt(
                                (spawn_pos[0] - old_pos[0]) ** 2
                                + (spawn_pos[1] - old_pos[1]) ** 2
                                + (spawn_pos[2] - old_pos[2]) ** 2
                            )
                            if jump_distance > 48.0:
                                #region agent log
                                agent_debug_log("H25,H26,H27", "BotPythonBridge.py:update_entity", "player spawn position jumped for same uuid", {
                                    "entity_id": entity_id,
                                    "uuid": object_uuid,
                                    "name": meta.get("name", ""),
                                    "previous": previous_uuid_state,
                                    "spawn_pos": spawn_pos,
                                    "jump_distance": jump_distance,
                                    "client_pos": client.position,
                                    "packet_type": name,
                                })
                                #endregion
                log_entity_update(entity_id, packet, None, list(entities[entity_id]), force=meta.get("entity_type") == 155)
            elif name in ("RelEntityMove", "EntityMoveLook"):
                entity_id = int(packet.entity_id)
                pos = entities.get(entity_id)
                if pos is not None:
                    before = list(pos)
                    raw_delta = [float(packet.dx), float(packet.dy), float(packet.dz)]
                    pos[0] += float(packet.dx) / 4096.0
                    pos[1] += float(packet.dy) / 4096.0
                    pos[2] += float(packet.dz) / 4096.0
                    entity_meta.setdefault(entity_id, {})["last_position_update"] = time.time()
                    remember_player_position(entity_id)
                    log_entity_update(entity_id, packet, before, list(pos), raw_delta=raw_delta)
            elif name == "EntityTeleport":
                entity_id = int(packet.entity_id)
                before = list(entities.get(entity_id)) if entity_id in entities else None
                entities[entity_id] = [float(packet.x), float(packet.y), float(packet.z)]
                entity_meta.setdefault(entity_id, {})["last_position_update"] = time.time()
                remember_player_position(entity_id)
                log_entity_update(entity_id, packet, before, list(entities[entity_id]), force=True)
            elif getattr(packet, "name", "") == "sync_entity_position":
                try:
                    entity_id, pos, velocity, yaw, pitch, on_ground = decode_entity_position_sync_payload(packet.payload)
                    before = list(entities.get(entity_id)) if entity_id in entities else None
                    entities[entity_id] = [float(pos[0]), float(pos[1]), float(pos[2])]
                    meta = entity_meta.setdefault(entity_id, {})
                    meta["last_position_update"] = time.time()
                    remember_player_position(entity_id)
                    #region agent log
                    agent_debug_log("H28,H29,H30", "BotPythonBridge.py:update_entity", "sync_entity_position applied to entity", {
                        "entity_id": entity_id,
                        "before": before,
                        "after": list(entities[entity_id]),
                        "velocity": velocity,
                        "yaw": yaw,
                        "pitch": pitch,
                        "on_ground": on_ground,
                        "meta": {
                            "entity_type": meta.get("entity_type"),
                            "name": meta.get("name", ""),
                            "uuid": meta.get("uuid", ""),
                        },
                        "client_pos": client.position,
                    })
                    #endregion
                    log_entity_update(entity_id, packet, before, list(entities[entity_id]), force=meta.get("entity_type") == 155)
                except Exception as exc:
                    #region agent log
                    agent_debug_log("H28,H29,H30", "BotPythonBridge.py:update_entity", "sync_entity_position decode failed", {
                        "error": str(exc),
                        "payload_len": len(getattr(packet, "payload", b"")),
                        "packet_name": getattr(packet, "name", ""),
                    })
                    #endregion
            elif name == "EntityDestroy":
                for entity_id in packet.entity_ids:
                    removed_id = int(entity_id)
                    removed_meta = dict(entity_meta.get(removed_id, {}))
                    removed_pos = entities.get(removed_id)
                    removed_uuid = str(removed_meta.get("uuid", "") or "")
                    if removed_meta.get("entity_type") == 155 or removed_uuid in player_names_by_uuid:
                        #region agent log
                        cursor_debug_log("H6,H7,H8", "BotPythonBridge.py:update_entity", "player/known uuid removed from cache", {
                            "entity_id": removed_id,
                            "position": removed_pos,
                            "meta": removed_meta,
                            "known_name": player_names_by_uuid.get(removed_uuid, ""),
                            "was_target": cpvp_state.get("target_id") == removed_id,
                            "cpvp_enabled": cpvp_state.get("enabled"),
                            "entity_count_before_remove": len(entities),
                        })
                        #endregion
                    #region agent log
                    agent_debug_log("H7,H11", "BotPythonBridge.py:update_entity", "entity removed from cache", {
                        "entity_id": removed_id,
                        "position": removed_pos,
                        "meta": removed_meta,
                        "was_target": cpvp_state.get("target_id") == removed_id,
                        "was_follow_entity": follow_entity_target.get("entity_id") == removed_id,
                        "mode": cpvp_state.get("mode"),
                    })
                    #endregion
                    entities.pop(removed_id, None)
                    entity_meta.pop(removed_id, None)
                    if cpvp_state.get("target_id") == removed_id:
                        clear_combat_chase("target_destroyed", removed_id)
                    if follow_entity_target.get("entity_id") == removed_id:
                        reset_navigation_state(clear_follow=True, reason="follow_entity_destroyed", entity_id=removed_id)
                        follow_entity_target["missing_since"] = 0.0
            elif getattr(packet, "name", "") == "entity_status":
                try:
                    reader = BufferReader(packet.payload)
                    try:
                        entity_id = int(reader.read_i32())
                        status = int(reader.read_u8())
                    except Exception:
                        reader = BufferReader(packet.payload)
                        entity_id = int(reader.read_varint())
                        status = int(reader.read_u8())
                    if status == 3:
                        meta = entity_meta.setdefault(entity_id, {})
                        meta["dead"] = True
                        meta["dead_time"] = time.time()
                        if cpvp_state.get("target_id") == entity_id:
                            clear_combat_chase(f"{cpvp_state.get('mode')}_target_dead_status", entity_id)
                        if follow_entity_target.get("entity_id") == entity_id:
                            reset_navigation_state(clear_follow=True, reason="follow_entity_dead_status", entity_id=entity_id)
                        agent_debug_log("H38,H39", "BotPythonBridge.py:update_entity", "entity status marked target dead", {
                            "entity_id": entity_id,
                            "status": status,
                            "mode": cpvp_state.get("mode"),
                        })
                except Exception as exc:
                    agent_debug_log("H38,H39", "BotPythonBridge.py:update_entity", "entity status decode failed", {
                        "error": repr(exc),
                        "payload_size": len(getattr(packet, "payload", b"")),
                    })
            elif getattr(packet, "name", "") == "player_info":
                update_player_info(packet)
            elif name == "PlayerInfoUpdate":
                update_player_info(packet)
            elif hasattr(packet, "entity_id"):
                entity_id = int(getattr(packet, "entity_id"))
                if entity_id in entities:
                    log_entity_update(entity_id, packet, list(entities[entity_id]), list(entities[entity_id]))

        def update_player_info(packet):
            try:
                if hasattr(packet, "entries"):
                    for entry in packet.entries:
                        uuid_text = str(getattr(entry, "player_uuid", "") or "")
                        player_name = getattr(entry, "name", None)
                        remember_player_name(uuid_text, player_name)
                    for meta in entity_meta.values():
                        uuid_text = meta.get("uuid", "")
                        if uuid_text in player_names_by_uuid:
                            meta["name"] = player_names_by_uuid[uuid_text]
                    refresh_ignore_uuids()
                    #region agent log
                    cursor_debug_log("H1,H2", "BotPythonBridge.py:update_player_info", "player info entries applied", {
                        "source": "structured",
                        "actions": getattr(packet, "actions", None),
                        "entry_count": len(getattr(packet, "entries", [])),
                        "known_player_names": dict(list(player_names_by_uuid.items())[:16]),
                        "ignore_names": sorted(cpvp_state.get("ignore_names", set())),
                        "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                    })
                    #endregion
                    #region agent log
                    agent_debug_log("H37", "BotPythonBridge.py:update_player_info", "used pymcclient player info update", {
                        "actions": getattr(packet, "actions", None),
                        "count": len(getattr(packet, "entries", [])),
                        "known_names": dict(list(player_names_by_uuid.items())[:8]),
                    })
                    #endregion
                    return
                reader = BufferReader(packet.payload)
                actions = int(reader.read_u8())
                count = int(reader.read_varint())
                for _ in range(count):
                    uuid_text = str(reader.read_uuid())
                    if actions & 0x01:
                        player_name = reader.read_string()
                        remember_player_name(uuid_text, player_name)
                        prop_count = int(reader.read_varint())
                        for _prop in range(prop_count):
                            reader.read_string()
                            reader.read_string()
                            if reader.read_bool():
                                reader.read_string()
                    if actions & 0x02:
                        if reader.read_bool():
                            reader.read_uuid()
                            reader.read_i64()
                            reader.read_byte_array()
                            reader.read_byte_array()
                    if actions & 0x04:
                        reader.read_varint()
                    if actions & 0x08:
                        reader.read_bool()
                    if actions & 0x10:
                        reader.read_varint()
                    if actions & 0x20:
                        if reader.read_bool():
                            parsed = parse_nbt(reader.data[reader.offset:], require_all=False)
                            reader.read(parsed.consumed)
                    if actions & 0x40:
                        reader.read_varint()
                    if actions & 0x80:
                        reader.read_bool()
                for meta in entity_meta.values():
                    uuid_text = meta.get("uuid", "")
                    if uuid_text in player_names_by_uuid:
                        meta["name"] = player_names_by_uuid[uuid_text]
                refresh_ignore_uuids()
                #region agent log
                cursor_debug_log("H1,H2", "BotPythonBridge.py:update_player_info", "player info payload parsed", {
                    "source": "raw",
                    "actions": actions,
                    "entry_count": count,
                    "known_player_names": dict(list(player_names_by_uuid.items())[:16]),
                    "ignore_names": sorted(cpvp_state.get("ignore_names", set())),
                    "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                    "remaining": reader.remaining(),
                })
                #endregion
                #region agent log
                agent_debug_log("H37", "BotPythonBridge.py:update_player_info", "parsed player info update", {
                    "actions": actions,
                    "count": count,
                    "known_names": dict(list(player_names_by_uuid.items())[:8]),
                    "remaining": reader.remaining(),
                })
                #endregion
            except Exception as ex:
                agent_debug_log("H37", "BotPythonBridge.py:update_player_info", "failed to parse player info update", {
                    "error": repr(ex),
                    "payload_size": len(getattr(packet, "payload", b"")),
                    "payload_hex": getattr(packet, "payload", b"").hex()[:240],
                })
                #region agent log
                cursor_debug_log("H1", "BotPythonBridge.py:update_player_info", "player info parse failed", {
                    "error": repr(ex),
                    "payload_size": len(getattr(packet, "payload", b"")),
                    "payload_hex": getattr(packet, "payload", b"").hex()[:240],
                })
                #endregion
                return

        def parse_slot(reader):
            if reader.remaining() <= 0:
                return None
            start_offset = reader.offset
            count = int(reader.read_varint())
            if count <= 0:
                return {"item_id": 0, "count": 0, "raw": reader.data[start_offset:reader.offset].hex()}
            item_id = int(reader.read_varint())
            added_count = max(0, int(reader.read_varint()))
            removed_count = max(0, int(reader.read_varint()))
            for _ in range(added_count):
                component_type = reader.read_varint()
                skip_data_component(reader, component_type)
            for _ in range(removed_count):
                reader.read_varint()
            return {"item_id": item_id, "count": count, "raw": reader.data[start_offset:reader.offset].hex()}

        def skip_data_component(reader, component_type):
            if component_type in {4, 20, 22, 34, 36, 38, 39, 40}:
                return
            if component_type in {
                1, 2, 3, 7, 8, 12, 19, 30, 31, 44, 46, 50, 61, 71,
                79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91,
                92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103,
            }:
                reader.read_varint()
                return
            if component_type in {21}:
                reader.read_bool()
                return
            if component_type in {10, 35, 69, 76}:
                reader.read_string()
                return
            if component_type in {0, 6, 9, 56, 57, 58}:
                skip_nbt(reader)
                return
            if component_type == 11:
                for _ in range(reader.read_varint()):
                    skip_nbt(reader)
                return
            if component_type == 13:
                for _ in range(reader.read_varint()):
                    reader.read_varint()
                    reader.read_varint()
                reader.read_bool()
                return
            if component_type == 18:
                reader.read_bool()
                for _ in range(reader.read_varint()):
                    reader.read_varint()
                return
            if component_type in {42, 43}:
                reader.read_i32()
                if component_type == 42:
                    reader.read_bool()
                return
            raise ProtocolError(f"Unsupported item component type {component_type}")

        def skip_nbt(reader):
            parsed = parse_nbt(reader.data[reader.offset:], named_root=False, require_all=False)
            if parsed.consumed <= 0:
                raise NBTParseError("NBT parser consumed no bytes")
            reader.offset += parsed.consumed

        def parse_raw_slot(raw_item):
            try:
                reader = BufferReader(raw_item)
                return parse_slot(reader)
            except Exception:
                return None

        def parse_window_items(raw_items):
            try:
                reader = BufferReader(raw_items)
                count = int(reader.read_varint())
                slots = {}
                for slot in range(max(0, count)):
                    item = parse_slot(reader)
                    if item is not None:
                        slots[slot] = item
                return slots
            except Exception:
                return None

        def map_player_inventory_slot(slot):
            slot = int(slot)
            if 0 <= slot <= 8:
                return slot + 36
            return slot

        def handle_set_player_inventory(packet):
            try:
                reader = BufferReader(packet.payload)
                slot = map_player_inventory_slot(reader.read_varint())
                item = parse_slot(reader)
                if item is not None and slot >= 0:
                    container["slots"][slot] = item
                    emit_inventory()
            except Exception as exc:
                emit("message", message=f"解析玩家背包槽位失败: {type(exc).__name__} {exc}")

        def slot_entry(slot, item):
            item = item or {"item_id": 0, "count": 0}
            item_id = int(item.get("item_id", 0) or 0)
            count = int(item.get("count", 0) or 0)
            return {"slot": int(slot), "item_id": item_id, "count": count,
                    "label": f"id:{item_id}" if item_id > 0 else "",
                    "raw": str(item.get("raw", "") or "")}

        def compact_hotbar_snapshot():
            try:
                return [
                    {key: item.get(key) for key in ("slot", "item_id", "count", "label", "raw")}
                    for item in build_inventory_snapshot().get("hotbar", [])
                    if int(item.get("count", 0) or 0) > 0 or int(item.get("item_id", 0) or 0) > 0
                ]
            except Exception:
                return []

        def selected_item_snapshot():
            slot = int(getattr(client, "selected_hotbar_slot", 0) or 0)
            snapshot = build_inventory_snapshot()
            for item in snapshot.get("hotbar", []):
                item_slot = int(item.get("slot", -1) or -1)
                if item_slot in (slot, slot + 36):
                    return {key: item.get(key) for key in ("slot", "item_id", "count", "label", "raw")}
            return {"slot": slot, "item_id": 0, "count": 0, "label": "", "raw": ""}

        def hotbar_slot_from_item(item):
            item_slot = int(item.get("slot", 0) or 0)
            if item_slot >= 36:
                item_slot -= 36
            return max(0, min(8, item_slot))

        def item_id_from_snapshot(item):
            try:
                return int(item.get("item_id", 0) or 0)
            except Exception:
                return 0

        def build_inventory_snapshot():
            slots = container["slots"]
            sorted_slots = sorted(slots)
            if not sorted_slots:
                return {"hotbar": [], "inventory": [], "container": []}
            total_slots = max(sorted_slots) + 1
            has_container = container["window_id"] is not None and int(container["window_id"]) > 0
            if has_container and total_slots > 36:
                player_start = max(0, total_slots - 36)
                inventory_range = range(player_start, player_start + 27)
                hotbar_range = range(player_start + 27, player_start + 36)
                container_range = range(0, player_start)
            else:
                inventory_range = range(9, min(total_slots, 36))
                hotbar_range = range(36, min(total_slots, 45))
                container_range = range(0, 0)
            return {
                "hotbar": [slot_entry(slot, slots.get(slot)) for slot in hotbar_range],
                "inventory": [slot_entry(slot, slots.get(slot)) for slot in inventory_range],
                "container": [slot_entry(slot, slots.get(slot)) for slot in container_range],
            }

        def emit_inventory():
            snapshot = build_inventory_snapshot()
            emit("inventory",
                 window_id=-1 if container["window_id"] is None else int(container["window_id"]),
                 window_type=-1 if container["type"] is None else int(container["type"]),
                 state_id=int(container["state_id"]),
                 hotbar=snapshot["hotbar"],
                 inventory=snapshot["inventory"],
                 container=snapshot["container"],
                 raw_items=client.raw_window_items.hex(),
                 raw_slots={str(slot): raw.hex() for slot, raw in client.window_slots.items()})

        def update_container(packet):
            name = type(packet).__name__
            if name == "OpenWindow":
                container["window_id"] = int(packet.window_id)
                container["type"] = int(packet.inventory_type)
                container["state_id"] = 0
                container["slots"].clear()
                emit("message", message=f"容器已打开 id={container['window_id']} type={container['type']}")
                emit_inventory()
            elif name == "WindowItems":
                if int(packet.window_id) > 0:
                    container["window_id"] = int(packet.window_id)
                    container["state_id"] = int(packet.state_id)
                parsed = parse_window_items(packet.raw_items)
                if parsed is not None:
                    container["slots"] = parsed
                emit_inventory()
            elif name == "SetSlot":
                if int(packet.window_id) > 0:
                    container["window_id"] = int(packet.window_id)
                    container["state_id"] = int(packet.state_id)
                if int(packet.window_id) >= 0 and int(packet.slot) >= 0:
                    item = parse_raw_slot(packet.raw_item)
                    if item is not None:
                        container["slots"][int(packet.slot)] = item
                emit_inventory()
            elif name == "CloseWindow":
                if int(packet.window_id) > 0 and container["window_id"] == int(packet.window_id):
                    container["window_id"] = None
                    container["state_id"] = 0
                    container["type"] = None
                    container["slots"].clear()
                    emit_inventory()

        def attr_or_key(value, key, default=None):
            if isinstance(value, dict):
                return value.get(key, default)
            return getattr(value, key, default)

        def handle_window_opened(*args, **kwargs):
            source = args[0] if args else kwargs
            window_id = attr_or_key(source, "window_id", attr_or_key(source, "id", kwargs.get("window_id")))
            inventory_type = attr_or_key(source, "inventory_type", attr_or_key(source, "type", kwargs.get("inventory_type")))
            title = attr_or_key(source, "title", kwargs.get("title", ""))
            if window_id is None:
                return
            container["window_id"] = int(window_id)
            container["type"] = None if inventory_type is None else int(inventory_type)
            container["state_id"] = int(attr_or_key(source, "state_id", kwargs.get("state_id", 0)) or 0)
            container["slots"].clear()
            emit("message", message=f"容器事件打开 id={container['window_id']} type={container['type']} title={title}")
            emit_inventory()

        def handle_window_closed(*args, **kwargs):
            source = args[0] if args else kwargs
            window_id = attr_or_key(source, "window_id", attr_or_key(source, "id", kwargs.get("window_id")))
            if window_id is None or (int(window_id) > 0 and container["window_id"] == int(window_id)):
                container["window_id"] = None
                container["state_id"] = 0
                container["type"] = None
                container["slots"].clear()
                emit_inventory()

        def clear_runtime_state_for_transfer(reason="unknown"):
            now = time.time()
            for entity_id in list(entities):
                remember_player_position(entity_id)
            prune_player_uuid_history(now)
            #region agent log
            agent_debug_log("H7,H11,H40", "BotPythonBridge.py:clear_runtime_state_for_transfer", "clearing runtime entity cache", {
                "reason": reason,
                "entity_count": len(entities),
                "player_entities": [
                    entity_debug_info(entity_id)
                    for entity_id in list(entities)
                    if entity_meta.get(int(entity_id), {}).get("entity_type") == 155
                ],
                "player_uuid_history": dict(list(player_uuid_history.items())[:8]),
                "position": client.position,
                "cpvp_enabled": cpvp_state.get("enabled"),
            })
            #endregion
            entities.clear()
            entity_meta.clear()
            container["window_id"] = None
            container["state_id"] = 0
            container["type"] = None
            container["slots"].clear()
            follow_target["target"] = None
            follow_entity_target["entity_id"] = None
            follow_entity_target["missing_since"] = 0.0
            fly_target["target"] = None
            path_cache["target"] = None
            path_cache["path"] = []
            physics["vy"] = 0.0
            physics["on_ground"] = True
            physics["blocked_ticks"] = 0
            physics["no_progress_ticks"] = 0
            physics["progress_key"] = None
            physics["progress_distance"] = None
            physics["progress_time"] = 0.0
            cpvp_state["enabled"] = False
            cpvp_state["target_id"] = None
            cpvp_state["ignore_uuids"] = set()
            cpvp_state["anchor_state"] = 0
            cpvp_state["anchor_pos"] = None
            cpvp_state["anchor_shield"] = None
            cpvp_state["anchor_wait"] = 0
            cpvp_state["anchor_detonate_attempts"] = 0
            cpvp_state["anchor_confirm_wait"] = 0
            cpvp_state["aggressive"] = False
            cpvp_state["last_placed_crystal"] = None
            cpvp_state["last_runtime_clear"] = now
            sync_state["pause_until"] = 0.0
            sync_state["last_pos"] = None
            sync_state["awaiting_play_position"] = True

        def handle_transfer(packet):
            host_value = attr_or_key(packet, "host", "")
            port_value = attr_or_key(packet, "port", 25565)
            clear_runtime_state_for_transfer("transfer")
            emit("transfer", host=str(host_value), port=int(port_value))

        def handle_server_switch(packet):
            clear_runtime_state_for_transfer("server_switch")
            entity_id = attr_or_key(packet, "entity_id", "")
            emit("server_switch", entity_id=str(entity_id))

        def handle_configuration_started(_packet):
            sync_state["pause_until"] = time.time() + 0.5
            emit("message", message="服务器开始配置阶段，等待转服/切换完成")

        def handle_play_ready(_packet):
            sync_state["pause_until"] = time.time() + 0.25
            emit("message", message="配置阶段完成，已回到Play状态")

        def register_window_events():
            if not hasattr(client, "on"):
                emit("message", message="pymcclient 不支持 client.on，使用包监听容器事件")
                return
            try:
                client.on("window_opened", handle_window_opened)
                client.on("window_closed", handle_window_closed)
                client.on("transfer", handle_transfer)
                client.on("server_switch", handle_server_switch)
                client.on("configuration_started", handle_configuration_started)
                client.on("play_ready", handle_play_ready)
                client.on("set_player_inventory", handle_set_player_inventory)
                for event_name in ("system_chat", "action_bar", "profileless_chat", "player_chat", "chat_suggestions"):
                    client.on(event_name, handle_log_packet(event_name))
                emit("message", message="已注册 pymcclient window/container/inventory/log 事件")
            except Exception as exc:
                emit("message", message=f"注册窗口事件失败: {type(exc).__name__} {exc}")

        def click_container_slot(slot, button=0, mode=1):
            window_id = 0 if container["window_id"] is None else int(container["window_id"])
            state_id = int(container["state_id"])
            if hasattr(client, "click_window_slot"):
                client.click_window_slot(int(slot), window_id=window_id, state_id=state_id, button=int(button), mode=int(mode))
                emit("message", message=f"已点击窗口 {window_id} 槽位 {slot} button={button} mode={mode}")
                return
            payload = bytearray()
            payload += encode_varint(window_id)
            payload += encode_varint(state_id)
            payload += int(slot).to_bytes(2, "big", signed=True)
            payload += int(button).to_bytes(1, "big", signed=True)
            payload += encode_varint(int(mode))
            payload += encode_varint(0)  # Changed slots; server will resync if needed.
            payload += b"\\x00"  # Empty carried Hashed Slot.
            client.connection.send_packet(0x11, bytes(payload))
            emit("message", message=f"已点击窗口 {window_id} 槽位 {slot} button={button} mode={mode}")

        def close_current_container():
            window_id = container["window_id"]
            if window_id is None:
                emit("message", message="当前没有打开的容器")
                return
            client.close_container(int(window_id))
            emit("message", message=f"已关闭容器 id={window_id}")
            container["window_id"] = None
            container["state_id"] = 0
            container["type"] = None

        def inventory_slot_to_dict(slot):
            if slot is None:
                return None
            item = getattr(slot, "item", None)
            if item is None:
                return None
            raw = getattr(slot, "raw_item", getattr(item, "raw", b"")) or b""
            return {
                "window_id": int(getattr(slot, "window_id", 0)),
                "slot": int(getattr(slot, "slot", -1)),
                "item_id": getattr(item, "item_id", None),
                "count": int(getattr(item, "count", 0) or 0),
                "raw": raw.hex() if isinstance(raw, (bytes, bytearray)) else "",
                "summary": item.summary() if hasattr(item, "summary") else "",
            }

        """, """
        class Position:
            def __init__(self, api, x, y, z):
                self.api = api
                self.x = float(x)
                self.y = float(y)
                self.z = float(z)

            def __iter__(self):
                yield self.x
                yield self.y
                yield self.z

            def __repr__(self):
                return f"Position(x={self.x:.2f}, y={self.y:.2f}, z={self.z:.2f})"

            def tuple(self):
                return (self.x, self.y, self.z)

            def block_pos(self):
                return (math.floor(self.x), math.floor(self.y), math.floor(self.z))

            def offset(self, x=0.0, y=0.0, z=0.0):
                return Position(self.api, self.x + float(x), self.y + float(y), self.z + float(z))

            def distance_to(self, other, y=None, z=None):
                ox, oy, oz = coerce_xyz(other, y, z)
                return math.sqrt((self.x - ox) ** 2 + (self.y - oy) ** 2 + (self.z - oz) ** 2)

            def look_at(self):
                self.api.look_at(self.x, self.y, self.z)

            def goto(self, stop=0.45):
                self.api.goto(self.x, self.y, self.z, stop=stop)

        class Item:
            def __init__(self, data):
                self.data = dict(data or {})
                self.window_id = int(self.data.get("window_id", 0) or 0)
                self.slot = int(self.data.get("slot", -1) or -1)
                self.item_id = self.data.get("item_id")
                self.count = int(self.data.get("count", 0) or 0)
                self.raw = str(self.data.get("raw", "") or "")
                self.summary = str(self.data.get("summary", self.data.get("label", "")) or "")

            @property
            def is_empty(self):
                return self.count <= 0 or not self.item_id

            def __bool__(self):
                return not self.is_empty

            def __repr__(self):
                return f"Item(slot={self.slot}, item_id={self.item_id}, count={self.count})"

            def dict(self):
                return dict(self.data)

        class Block:
            def __init__(self, api, x, y, z, name=None, state_id=None):
                self.api = api
                self.x = int(x)
                self.y = int(y)
                self.z = int(z)
                self.name = name
                self.state_id = state_id

            @classmethod
            def from_dict(cls, api, data):
                if data is None:
                    return None
                return cls(api, data.get("x"), data.get("y"), data.get("z"), data.get("name"), data.get("state_id"))

            def __repr__(self):
                return f"Block({self.x}, {self.y}, {self.z}, name={self.name!r})"

            def tuple(self):
                return (self.x, self.y, self.z)

            def dict(self):
                return {"x": self.x, "y": self.y, "z": self.z, "name": self.name, "state_id": self.state_id}

            @property
            def distance(self):
                pos = self.api.pos
                return None if pos is None else pos.distance_to((self.x + 0.5, self.y + 0.5, self.z + 0.5))

            @property
            def is_air(self):
                name = normalize_block_name(self.name)
                return name in {"air", "cave_air", "void_air"}

            @property
            def passable(self):
                return is_passable_name(self.name)

            def look_at(self):
                self.api.look_at(self.x + 0.5, self.y + 0.5, self.z + 0.5)

            def use(self, face=1):
                self.api.use_block(self.x, self.y, self.z, face=face)

            def dig_start(self, face=1):
                self.api.dig_start(self.x, self.y, self.z, face=face)

            def dig_stop(self, face=1):
                self.api.dig_stop(self.x, self.y, self.z, face=face)

        class Entity:
            def __init__(self, api, entity_id, position, meta=None):
                self.api = api
                self.entity_id = int(entity_id)
                self.position = position if isinstance(position, Position) else Position(api, *position)
                self.meta = dict(entity_meta.get(self.entity_id, {}))
                if meta:
                    self.meta.update(meta)
                self.entity_type = self.meta.get("entity_type")
                self.uuid = self.meta.get("uuid", "")
                self.name = self.meta.get("name", "")

            def __repr__(self):
                return f"Entity(entity_id={self.entity_id}, position={self.position!r})"

            def dict(self):
                return {
                    "entity_id": self.entity_id,
                    "position": self.position.tuple(),
                    "distance": self.distance,
                    "entity_type": self.entity_type,
                    "uuid": self.uuid,
                    "name": self.name,
                }

            @property
            def distance(self):
                pos = self.api.pos
                return None if pos is None else pos.distance_to(self.position)

            def look_at(self):
                self.api.look_at(self.position.x, self.position.y + 1.0, self.position.z)

            def attack(self):
                self.api.attack_entity(self.entity_id)

            def interact(self):
                self.api.interact_entity(self.entity_id)

        def coerce_xyz(value, y=None, z=None):
            if y is not None and z is not None:
                return float(value), float(y), float(z)
            if isinstance(value, Position):
                return value.x, value.y, value.z
            if isinstance(value, Block):
                return float(value.x), float(value.y), float(value.z)
            if isinstance(value, Entity):
                return value.position.x, value.position.y, value.position.z
            return float(value[0]), float(value[1]), float(value[2])

        def coerce_entity_id(value):
            return value.entity_id if isinstance(value, Entity) else int(value)

        def query_text_matches(value, query):
            if query is None:
                return True
            value = "" if value is None else str(value)
            if isinstance(query, (list, tuple, set)):
                return any(query_text_matches(value, item) for item in query)
            query = str(query)
            if query.startswith("="):
                return value == query[1:]
            if ":" not in query and ":" in value:
                value = value.split(":", 1)[1]
            return query.lower() in value.lower()

        def set_movement_speed(speed=None, walk=None, fly=None):
            if speed is not None:
                walk = speed
                fly = speed
            if walk is not None:
                movement_settings["walk_speed"] = max(0.03, min(0.34, float(walk)))
            if fly is not None:
                movement_settings["fly_speed"] = max(0.05, min(0.34, float(fly)))
            return dict(movement_settings)

        def query_entities_raw(center=None, radius=64.0, limit=None, predicate=None, sort=True, name=None, entity_type=None, uuid=None, min_radius=0.0):
            origin = client.position if center is None else coerce_xyz(center)
            if origin is None:
                return []
            ox, oy, oz = origin
            max_dist_sq = float(radius) * float(radius)
            min_dist_sq = max(0.0, float(min_radius)) * max(0.0, float(min_radius))
            found = []
            for entity_id, pos in list(entities.items()):
                dx = float(pos[0]) - ox
                dy = float(pos[1]) - oy
                dz = float(pos[2]) - oz
                dist_sq = dx * dx + dy * dy + dz * dz
                if dist_sq > max_dist_sq or dist_sq < min_dist_sq:
                    continue
                meta = entity_meta.get(int(entity_id), {})
                if name is not None and not query_text_matches(meta.get("name", ""), name):
                    continue
                if entity_type is not None:
                    meta_type = meta.get("entity_type")
                    if isinstance(entity_type, (list, tuple, set)):
                        if meta_type not in entity_type and str(meta_type) not in {str(item) for item in entity_type}:
                            continue
                    elif meta_type != entity_type and str(meta_type) != str(entity_type):
                        continue
                if uuid is not None and not query_text_matches(meta.get("uuid", ""), uuid):
                    continue
                entry = {
                    "entity_id": int(entity_id),
                    "position": tuple(pos),
                    "distance": math.sqrt(dist_sq),
                    "entity_type": meta.get("entity_type"),
                    "uuid": meta.get("uuid", ""),
                    "name": meta.get("name", ""),
                }
                if predicate is not None and not predicate(Entity(NoneApi(), entity_id, pos)):
                    continue
                found.append(entry)
            if sort:
                found.sort(key=lambda item: item["distance"])
            if limit is not None:
                found = found[:max(0, int(limit))]
            return found

        def block_query_candidates(center=None, radius=8):
            origin = client.position if center is None else coerce_xyz(center)
            if origin is None:
                return []
            ox, oy, oz = (math.floor(origin[0]), math.floor(origin[1]), math.floor(origin[2]))
            if hasattr(client, "world") and hasattr(client.world, "get_nearby_blocks"):
                return list(client.world.get_nearby_blocks(ox, oy, oz, radius=max(0, int(radius))))
            if hasattr(client, "get_nearby_blocks") and center is None:
                return list(client.get_nearby_blocks(radius=max(0, int(radius))))
            return []

        def query_blocks_raw(name=None, center=None, radius=8, limit=256, predicate=None, sort=True, passable=None, solid=None, min_radius=0.0):
            origin = client.position if center is None else coerce_xyz(center)
            if origin is None:
                return []
            ox, oy, oz = origin
            found = []
            for (x, y, z), state_id in block_query_candidates(center=center, radius=radius):
                info = client.get_block_info(int(x), int(y), int(z))
                block_name_value = getattr(info, "name", None) if info is not None else None
                if name is not None and not query_text_matches(block_name_value, name):
                    continue
                is_passable_block = is_passable_name(block_name_value)
                if passable is not None and is_passable_block != bool(passable):
                    continue
                if solid is not None and is_passable_block == bool(solid):
                    continue
                distance = math.sqrt((int(x) + 0.5 - ox) ** 2 + (int(y) + 0.5 - oy) ** 2 + (int(z) + 0.5 - oz) ** 2)
                if distance < max(0.0, float(min_radius)):
                    continue
                entry = {
                    "x": int(x), "y": int(y), "z": int(z),
                    "name": block_name_value, "state_id": int(state_id),
                    "distance": distance,
                }
                if predicate is not None and not predicate(Block(NoneApi(), entry["x"], entry["y"], entry["z"], entry["name"], entry["state_id"])):
                    continue
                found.append(entry)
            if sort:
                found.sort(key=lambda item: item["distance"])
            if limit is not None:
                found = found[:max(0, int(limit))]
            return found

        """, """
        CRYSTAL_ENTITY_TYPES = {29, 30, 31, 32, 45, 63}
        PLAYER_ENTITY_TYPES = {155}
        PLAYER_ENTITY_TYPE_NAME_HINTS = ("player",)
        CRYSTAL_ENTITY_TYPE_NAME_HINTS = ("end_crystal", "crystal")
        CPVP_TARGET_RANGE = 96.0
        CPVP_CHASE_STOP = 4.2
        PVE_CHASE_STOP = 2.7
        CPVP_BREAK_RANGE = 4.8
        CPVP_PLACE_RANGE = 4.8
        CPVP_MELEE_RANGE = 3.1
        CPVP_MIN_DAMAGE = 4.0
        CPVP_MAX_SELF_DAMAGE = 14.0
        CPVP_MAX_TARGET_VERTICAL = 8.0
        PVE_MAX_TARGET_VERTICAL = 8.0
        PVE_INVALID_ATTACK_TYPES = {71, 103}
        CPVP_UNKNOWN_NAME_GRACE_SECONDS = 1.5
        CPVP_SPAWN_WAIT_SECONDS = 3.0
        PLAYER_UUID_HISTORY_TTL_SECONDS = 20.0
        PVE_STUCK_SECONDS = 4.0
        PVE_RETARGET_SECONDS = 2.0
        PVE_STALE_POSITION_SECONDS = 5.0
        FOLLOW_ENTITY_MISSING_SECONDS = 2.0

        def entity_position(entity_id):
            pos = entities.get(int(entity_id))
            return None if pos is None else (float(pos[0]), float(pos[1]), float(pos[2]))

        def entity_distance_to_player(entity_id):
            pos = client.position
            epos = entity_position(entity_id)
            if pos is None or epos is None:
                return 1.0e9
            return math.sqrt((epos[0] - pos[0]) ** 2 + (epos[1] - pos[1]) ** 2 + (epos[2] - pos[2]) ** 2)

        def entity_distance_parts(entity_id):
            pos = client.position
            epos = entity_position(entity_id)
            if pos is None or epos is None:
                return {"distance": None, "horizontal": None, "vertical": None}
            dx = float(epos[0]) - float(pos[0])
            dy = float(epos[1]) - float(pos[1])
            dz = float(epos[2]) - float(pos[2])
            return {
                "distance": math.sqrt(dx * dx + dy * dy + dz * dz),
                "horizontal": math.sqrt(dx * dx + dz * dz),
                "vertical": abs(dy),
            }

        def entity_position_age(entity_id):
            meta = entity_meta.get(int(entity_id), {})
            last_update = meta.get("last_position_update")
            if not last_update:
                return None
            return max(0.0, time.time() - float(last_update))

        def entity_debug_info(entity_id):
            meta = entity_meta.get(int(entity_id), {})
            return {
                "entity_id": int(entity_id),
                "position": entity_position(entity_id),
                "distance": entity_distance_to_player(entity_id),
                "distance_parts": entity_distance_parts(entity_id),
                "entity_type": meta.get("entity_type"),
                "name": meta.get("name", ""),
                "uuid": meta.get("uuid", ""),
                "is_crystal": is_crystal_entity(entity_id),
                "first_seen": meta.get("first_seen"),
                "last_position_update": meta.get("last_position_update"),
                "position_age": entity_position_age(entity_id),
                "dead": bool(meta.get("dead", False)),
                "unknown_name_wait_ms": cpvp_unknown_name_wait_ms(entity_id),
            }

        def recent_player_uuid_history(max_age=None):
            prune_player_uuid_history(max_age=max_age)
            return {
                player_uuid: dict(history)
                for player_uuid, history in player_uuid_history.items()
            }

        def is_crystal_entity(entity_id):
            meta = entity_meta.get(int(entity_id), {})
            name = str(meta.get("name", "") or "").lower()
            type_name = str(meta.get("type_name", "") or "").lower()
            entity_type = meta.get("entity_type")
            return (
                "crystal" in name
                or entity_type in CRYSTAL_ENTITY_TYPES
                or any(hint in type_name for hint in CRYSTAL_ENTITY_TYPE_NAME_HINTS)
            )

        def is_ignored_cpvp_target(entity_id):
            ignore = cpvp_state["ignore_names"]
            ignore_uuids = cpvp_state.get("ignore_uuids", set())
            if not ignore and not ignore_uuids:
                return False
            meta = entity_meta.get(int(entity_id), {})
            object_uuid = str(meta.get("uuid", "") or "")
            if object_uuid and object_uuid in ignore_uuids:
                return True
            name = str(meta.get("name", "") or "").lower()
            if name:
                return name in ignore
            if cpvp_state.get("mode") == "cpvp" and cpvp_target_is_player(entity_id) and "unknown_names" not in cpvp_state["warned_items"]:
                cpvp_state["warned_items"].add("unknown_names")
                emit("message", message="CPVP: 部分玩家名未知，会短暂等待名字解析后再按UUID/名字过滤")
            return False

        def cpvp_unknown_name_wait_ms(entity_id):
            if cpvp_state.get("mode") != "cpvp" or not cpvp_state.get("ignore_names"):
                return 0
            meta = entity_meta.get(int(entity_id), {})
            if str(meta.get("name", "") or "").strip():
                return 0
            object_uuid = str(meta.get("uuid", "") or "")
            if object_uuid and object_uuid in cpvp_state.get("ignore_uuids", set()):
                return 0
            if not cpvp_target_is_player(entity_id):
                return 0
            first_seen = float(meta.get("first_seen") or 0.0)
            start_time = float(cpvp_state.get("start_time") or 0.0)
            wait_from = first_seen if first_seen > 0.0 else start_time
            remaining = wait_from + CPVP_UNKNOWN_NAME_GRACE_SECONDS - time.time()
            return max(0, int(remaining * 1000))

        def cpvp_target_name_unknown_waiting(entity_id):
            return cpvp_unknown_name_wait_ms(entity_id) > 0

        def cpvp_recent_nonignored_player_history():
            ignore_names = cpvp_state.get("ignore_names", set())
            ignore_uuids = cpvp_state.get("ignore_uuids", set())
            recent = []
            for player_uuid, history in recent_player_uuid_history().items():
                name = str(history.get("name", "") or "")
                if player_uuid in ignore_uuids or (name and name.lower() in ignore_names):
                    continue
                recent.append({"uuid": player_uuid, **history})
            return recent

        def cpvp_should_wait_for_player_spawn():
            if cpvp_state.get("mode") != "cpvp":
                return False
            if any(cpvp_target_is_player(entity_id) for entity_id in list(entities)):
                return False
            if not cpvp_recent_nonignored_player_history():
                return False
            wait_from = max(float(cpvp_state.get("start_time") or 0.0), float(cpvp_state.get("last_runtime_clear") or 0.0))
            return time.time() < wait_from + CPVP_SPAWN_WAIT_SECONDS

        def reset_navigation_state(clear_follow=False, reason="", entity_id=None):
            had_state = bool(path_cache["path"] or path_cache["target"] or follow_target["target"] or follow_entity_target["entity_id"] or physics["progress_key"])
            if clear_follow:
                follow_target["target"] = None
                follow_entity_target["entity_id"] = None
                follow_entity_target["missing_since"] = 0.0
            path_cache["target"] = None
            path_cache["path"] = []
            physics["blocked_ticks"] = 0
            physics["no_progress_ticks"] = 0
            physics["progress_key"] = None
            physics["progress_distance"] = None
            physics["progress_time"] = 0.0
            if reason and had_state:
                agent_debug_log("H38,H39", "BotPythonBridge.py:reset_navigation_state", "navigation state reset", {
                    "reason": reason,
                    "entity_id": entity_id,
                    "mode": cpvp_state.get("mode"),
                    "target_id": cpvp_state.get("target_id"),
                    "position": client.position,
                })

        def clear_combat_chase(reason, entity_id=None):
            cpvp_state["target_id"] = None
            cpvp_state["anchor_state"] = 0
            cpvp_state["anchor_pos"] = None
            cpvp_state["anchor_shield"] = None
            cpvp_state["anchor_wait"] = 0
            cpvp_state["anchor_detonate_attempts"] = 0
            cpvp_state["anchor_confirm_wait"] = 0
            cpvp_state["last_placed_crystal"] = None
            cpvp_state["pve_chase"] = {}
            reset_navigation_state(clear_follow=False, reason=reason, entity_id=entity_id)

        def cpvp_log(message, interval=1.5):
            now = time.time()
            if now - cpvp_state["last_log"] >= interval:
                cpvp_state["last_log"] = now
                emit("message", message=message)

        def cpvp_search_cache_key(target_id, target_pos, player_pos):
            return (
                int(target_id),
                tuple(math.floor(float(value)) for value in target_pos),
                tuple(math.floor(float(value)) for value in player_pos),
                cpvp_state.get("mode"),
                bool(cpvp_state.get("aggressive")),
            )

        def cpvp_cached_search(cache_name, key, ttl):
            cache = cpvp_state.get(cache_name) or {}
            if cache.get("key") == key and time.time() - float(cache.get("time", 0.0)) < ttl:
                return True, cache.get("value")
            return False, None

        def cpvp_store_cached_search(cache_name, key, value):
            cpvp_state[cache_name] = {"key": key, "time": time.time(), "value": value}
            return value

        def cpvp_parse_bool(value):
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(value)
            text = str(value or "").strip().lower()
            return text in {"1", "true", "yes", "y", "on", "aggressive", "aggro", "激进"}

        def cpvp_remember_selected_item(role):
            item = selected_item_snapshot()
            item_id = item_id_from_snapshot(item)
            if item_id > 0:
                cpvp_state.setdefault("item_ids", {})[str(role)] = item_id
            return item

        def select_hotbar_item(keywords, fallback_slot=None):
            keywords = tuple(str(k).lower() for k in keywords)
            inv = build_inventory_snapshot()
            matched = None
            for item in inv.get("hotbar", []):
                haystack = (str(item.get("label", "")) + " " + str(item.get("summary", ""))).lower()
                if item.get("count", 0) > 0 and any(keyword in haystack for keyword in keywords):
                    matched = item
                    client.select_hotbar_slot(hotbar_slot_from_item(item))
                    #region agent log
                    agent_debug_log("H34", "BotPythonBridge.py:select_hotbar_item", "cpvp hotbar selection matched item", {
                        "keywords": keywords,
                        "matched": {key: matched.get(key) for key in ("slot", "item_id", "count", "label", "raw")},
                        "selected_slot": client.selected_hotbar_slot,
                        "selected_item": selected_item_snapshot(),
                        "hotbar": compact_hotbar_snapshot(),
                    })
                    #endregion
                    return True
            if fallback_slot is not None:
                client.select_hotbar_slot(int(fallback_slot))
                #region agent log
                agent_debug_log("H34", "BotPythonBridge.py:select_hotbar_item", "cpvp hotbar selection fell back", {
                    "keywords": keywords,
                    "fallback_slot": int(fallback_slot),
                    "selected_slot": client.selected_hotbar_slot,
                    "selected_item": selected_item_snapshot(),
                    "hotbar": compact_hotbar_snapshot(),
                })
                #endregion
                return False
            return False

        def cpvp_select_crystal():
            ok = select_hotbar_item_id(client, ITEM_IDS_1_21_11.end_crystal)
            if not ok:
                ok = select_hotbar_item(("end_crystal", "crystal", "水晶"), fallback_slot=0)
            if ok:
                cpvp_remember_selected_item("crystal")
            if not ok and "crystal_slot" not in cpvp_state["warned_items"]:
                cpvp_state["warned_items"].add("crystal_slot")
                emit("message", message="CPVP: 未能按名称找到末影水晶，临时使用快捷栏0；请把水晶放在0号槽或副手")
            return ok

        def cpvp_hotbar_has_material(item_id, keywords):
            keywords = tuple(str(k).lower() for k in keywords)
            for item in build_inventory_snapshot().get("hotbar", []):
                if int(item.get("count", 0) or 0) <= 0:
                    continue
                if item_id_from_snapshot(item) == int(item_id):
                    return True
                haystack = (str(item.get("label", "")) + " " + str(item.get("summary", ""))).lower()
                if any(keyword in haystack for keyword in keywords):
                    return True
            return False

        def cpvp_anchor_materials_available():
            return (
                cpvp_hotbar_has_material(ITEM_IDS_1_21_11.respawn_anchor, ("respawn_anchor", "anchor", "重生锚"))
                and cpvp_hotbar_has_material(ITEM_IDS_1_21_11.glowstone, ("glowstone", "萤石"))
            )

        def cpvp_select_obsidian():
            ok = select_hotbar_item_id(client, ITEM_IDS_1_21_11.obsidian)
            if not ok:
                ok = select_hotbar_item(("obsidian", "黑曜"), fallback_slot=1)
            if ok:
                cpvp_remember_selected_item("obsidian")
            if not ok and "obsidian_slot" not in cpvp_state["warned_items"]:
                cpvp_state["warned_items"].add("obsidian_slot")
                emit("message", message="CPVP: 未能按名称找到黑曜石，临时使用快捷栏1；请把黑曜石放在1号槽")
            return ok

        def cpvp_select_anchor():
            ok = select_hotbar_item_id(client, ITEM_IDS_1_21_11.respawn_anchor)
            if not ok:
                ok = select_hotbar_item(("respawn_anchor", "anchor", "重生锚"), fallback_slot=2)
            if ok:
                cpvp_remember_selected_item("anchor")
            if not ok and "anchor_slot" not in cpvp_state["warned_items"]:
                cpvp_state["warned_items"].add("anchor_slot")
                emit("message", message="CPVP: 未能按名称找到重生锚，临时使用快捷栏2")
            return ok

        def cpvp_select_glowstone():
            ok = select_hotbar_item_id(client, ITEM_IDS_1_21_11.glowstone)
            if not ok:
                ok = select_hotbar_item(("glowstone", "萤石"), fallback_slot=3)
            if ok:
                cpvp_remember_selected_item("glowstone")
            if not ok and "glowstone_slot" not in cpvp_state["warned_items"]:
                cpvp_state["warned_items"].add("glowstone_slot")
                emit("message", message="CPVP: 未能按名称找到萤石，临时使用快捷栏3")
            return ok

        def cpvp_select_weapon():
            ok = select_hotbar_item(("sword", "axe", "剑", "斧"), fallback_slot=None)
            if ok:
                cpvp_remember_selected_item("weapon")
                return True
            return cpvp_select_anchor_detonator()

        def cpvp_select_anchor_detonator():
            item_ids = cpvp_state.get("item_ids", {}) or {}
            blocked_ids = {
                int(item_id)
                for item_id in item_ids.values()
                if isinstance(item_id, int) and int(item_id) > 0
            }
            snapshot = build_inventory_snapshot()
            empty_slot = None
            material_fallback_slots = {0, 1, 2, 3}
            safe_item = None
            fallback_item = None
            for item in snapshot.get("hotbar", []):
                slot = hotbar_slot_from_item(item)
                count = int(item.get("count", 0) or 0)
                item_id = item_id_from_snapshot(item)
                if count <= 0 or item_id <= 0:
                    if empty_slot is None:
                        empty_slot = slot
                    continue
                if item_id in blocked_ids:
                    continue
                if slot not in material_fallback_slots and safe_item is None:
                    safe_item = item
                elif fallback_item is None:
                    fallback_item = item
            chosen_item = safe_item if safe_item is not None else fallback_item
            if chosen_item is not None:
                client.select_hotbar_slot(hotbar_slot_from_item(chosen_item))
                cpvp_remember_selected_item("detonator")
                #region agent log
                agent_debug_log("H34,H40", "BotPythonBridge.py:cpvp_select_anchor_detonator", "selected non-material anchor detonator", {
                    "selected_slot": client.selected_hotbar_slot,
                    "selected_item": selected_item_snapshot(),
                    "blocked_item_ids": sorted(blocked_ids),
                    "material_fallback_slots": sorted(material_fallback_slots),
                    "hotbar": compact_hotbar_snapshot(),
                })
                #endregion
                return True
            if empty_slot is not None:
                client.select_hotbar_slot(empty_slot)
                #region agent log
                agent_debug_log("H34,H40", "BotPythonBridge.py:cpvp_select_anchor_detonator", "selected empty hand anchor detonator", {
                    "selected_slot": client.selected_hotbar_slot,
                    "selected_item": selected_item_snapshot(),
                    "blocked_item_ids": sorted(blocked_ids),
                    "material_fallback_slots": sorted(material_fallback_slots),
                    "hotbar": compact_hotbar_snapshot(),
                })
                #endregion
                return True
            client.select_hotbar_slot(0)
            #region agent log
            agent_debug_log("H34,H40", "BotPythonBridge.py:cpvp_select_anchor_detonator", "anchor detonator fell back to slot 0", {
                "selected_slot": client.selected_hotbar_slot,
                "selected_item": selected_item_snapshot(),
                "blocked_item_ids": sorted(blocked_ids),
                "material_fallback_slots": sorted(material_fallback_slots),
                "hotbar": compact_hotbar_snapshot(),
            })
            #endregion
            return False

        def cpvp_target_is_player(entity_id):
            meta = entity_meta.get(int(entity_id), {})
            type_name = str(meta.get("type_name", "") or "").lower()
            return (
                bool(str(meta.get("name", "") or "").strip())
                or meta.get("entity_type") in PLAYER_ENTITY_TYPES
                or any(hint in type_name for hint in PLAYER_ENTITY_TYPE_NAME_HINTS)
            )

        def sync_bridge_entity_from_tracker(tracked):
            entity_id = int(tracked.entity_id)
            position = tuple(float(value) for value in tracked.position)
            entities[entity_id] = [position[0], position[1], position[2]]
            meta = entity_meta.setdefault(entity_id, {})
            now_seen = time.time()
            meta.setdefault("first_seen", getattr(tracked, "first_seen", now_seen))
            meta["last_position_update"] = getattr(tracked, "last_update", now_seen)
            meta["uuid"] = str(getattr(tracked, "uuid", "") or "")
            meta["entity_type"] = getattr(tracked, "entity_type", None)
            meta["name"] = str(getattr(tracked, "name", "") or meta.get("name", ""))
            meta["dead"] = bool(getattr(tracked, "dead", False))
            if meta.get("entity_type") == 155:
                meta["type_name"] = "minecraft:player"
            elif meta.get("entity_type") == 45:
                meta["type_name"] = "minecraft:end_crystal"
            if meta["uuid"] and meta.get("entity_type") == 155:
                player_uuid_history[meta["uuid"]] = {
                    "entity_id": entity_id,
                    "pos": list(position),
                    "name": meta.get("name", ""),
                    "time": now_seen,
                }
            return entity_id

        def cpvp_aimed_entity():
            aimed = ray_aim(max(CPVP_PLACE_RANGE + 1.8, CPVP_MELEE_RANGE + 1.0))
            if not aimed or aimed.get("type") != "entity":
                return None
            entity_id = int(aimed.get("entity_id", -1))
            if entity_id < 0 or entity_id not in entities or is_crystal_entity(entity_id) or is_ignored_cpvp_target(entity_id):
                return None
            return entity_id

        def cpvp_target_reject_reason(entity_id):
            if is_crystal_entity(entity_id):
                return "crystal"
            if is_ignored_cpvp_target(entity_id):
                return "ignored"
            if cpvp_state.get("mode") == "pve":
                until = cpvp_state.get("temporarily_rejected_targets", {}).get(int(entity_id), 0.0)
                if until > time.time():
                    return "recently_unreachable"
            meta = entity_meta.get(int(entity_id), {})
            entity_type = meta.get("entity_type")
            if meta.get("dead"):
                return "dead"
            if cpvp_state.get("mode") == "cpvp" and sync_state.get("awaiting_play_position"):
                return "waiting_player_position"
            if cpvp_state.get("mode") == "pve" and entity_type in PVE_INVALID_ATTACK_TYPES:
                return "invalid_attack_type"
            if cpvp_state.get("mode") == "cpvp" and not cpvp_target_is_player(entity_id):
                return "not_player"
            if cpvp_state.get("mode") == "cpvp" and cpvp_target_name_unknown_waiting(entity_id):
                return "unknown_player_name_wait"
            player_pos = client.position
            target_pos = entity_position(entity_id)
            if player_pos is None or target_pos is None:
                return "missing_position"
            vertical = abs(float(target_pos[1]) - float(player_pos[1]))
            max_vertical = PVE_MAX_TARGET_VERTICAL if cpvp_state.get("mode") == "pve" else CPVP_MAX_TARGET_VERTICAL
            if vertical > max_vertical:
                return "vertical_gap"
            dist = entity_distance_to_player(entity_id)
            if not (0.8 < dist <= CPVP_TARGET_RANGE):
                return "range"
            return None

        def cpvp_valid_target(entity_id):
            return cpvp_target_reject_reason(entity_id) is None

        def cpvp_choose_target():
            # TODO: Resolve player targets from the current entity table proactively,
            # instead of depending on future SpawnEntity updates.
            current = cpvp_state.get("target_id")
            if current is not None:
                if current in entities and cpvp_valid_target(current):
                    return int(current)
                reason = "missing" if current not in entities else cpvp_target_reject_reason(current)
                clear_combat_chase(f"{cpvp_state.get('mode')}_target_invalid:{reason}", current)
            best = None
            best_dist = 1.0e9
            reject_counts = {}
            reject_samples = {}
            aimed = cpvp_aimed_entity() if cpvp_state.get("mode") == "cpvp" else None
            if aimed is not None and cpvp_valid_target(aimed):
                cpvp_state["target_id"] = int(aimed)
                return int(aimed)
            for entity_id in list(entities):
                reason = cpvp_target_reject_reason(entity_id)
                if reason is not None:
                    reject_counts[reason] = reject_counts.get(reason, 0) + 1
                    samples = reject_samples.setdefault(reason, [])
                    if len(samples) < 5:
                        samples.append(entity_debug_info(entity_id))
                    continue
                dist = entity_distance_to_player(entity_id)
                if dist < best_dist:
                    best = int(entity_id)
                    best_dist = dist
            if best is None and cpvp_state.get("mode") == "cpvp" and client.position is not None:
                try:
                    tracked = combat_controller.choose_target()
                    if tracked is not None:
                        tracked_id = sync_bridge_entity_from_tracker(tracked)
                        if cpvp_target_reject_reason(tracked_id) is None:
                            best = tracked_id
                            best_dist = entity_distance_to_player(tracked_id)
                            #region agent log
                            agent_debug_log("H6,H7,H8", "BotPythonBridge.py:cpvp_choose_target", "target recovered from pymcclient EntityTracker", {
                                "target": entity_debug_info(tracked_id),
                                "tracker_players": [
                                    {"entity_id": int(player.entity_id), "uuid": str(player.uuid), "name": player.name, "position": list(player.position)}
                                    for player in client.entities.players()
                                ],
                            })
                            #endregion
                except Exception as exc:
                    agent_debug_log("H6,H7,H8", "BotPythonBridge.py:cpvp_choose_target", "pymcclient EntityTracker target recovery failed", {
                        "error": repr(exc),
                    })
            cpvp_state["target_id"] = best
            cpvp_state["last_reject_counts"] = dict(reject_counts)
            cpvp_state["last_reject_samples"] = {
                reason: list(samples)
                for reason, samples in reject_samples.items()
            }
            now = time.time()
            if now - agent_debug["last_cpvp"] >= 1.0:
                agent_debug["last_cpvp"] = now
                target_pos = entity_position(best) if best is not None else None
                player_pos = client.position
                #region agent log
                nearest_entities = sorted(
                    (entity_debug_info(entity_id) for entity_id in list(entities)),
                    key=lambda item: (
                        item.get("distance_parts", {}).get("horizontal") is None,
                        item.get("distance_parts", {}).get("horizontal") or 1.0e9,
                    ),
                )[:8]
                nearest_player_like = sorted(
                    (
                        entity_debug_info(entity_id)
                        for entity_id in list(entities)
                        if cpvp_target_is_player(entity_id)
                    ),
                    key=lambda item: item.get("distance") if item.get("distance") is not None else 1.0e9,
                )[:8]
                #region agent log
                cursor_debug_log("H1,H2,H3,H4,H5", "BotPythonBridge.py:cpvp_choose_target", "target selection summary", {
                    "mode": cpvp_state.get("mode"),
                    "chosen": best,
                    "chosen_pos": target_pos,
                    "chosen_distance": best_dist if best is not None else None,
                    "client_position": player_pos,
                    "awaiting_play_position": sync_state.get("awaiting_play_position"),
                    "entity_count": len(entities),
                    "reject_counts": reject_counts,
                    "reject_samples": reject_samples,
                    "nearest_entities_by_horizontal": nearest_entities,
                    "nearest_player_like": nearest_player_like,
                    "aimed": aimed,
                    "ignore_names": sorted(cpvp_state.get("ignore_names", set())),
                    "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                    "known_player_names": dict(list(player_names_by_uuid.items())[:16]),
                    "recent_nonignored_player_history": cpvp_recent_nonignored_player_history()[:16],
                })
                #endregion
                agent_debug_log("H6,H7,H8", "BotPythonBridge.py:cpvp_choose_target", "combat target selection summary", {
                    "mode": cpvp_state.get("mode"),
                    "chosen": best,
                    "chosen_pos": target_pos,
                    "player_pos": player_pos,
                    "chosen_distance": best_dist if best is not None else None,
                    "entity_count": len(entities),
                    "reject_counts": reject_counts,
                    "reject_samples": reject_samples,
                    "nearest_entities_by_horizontal": nearest_entities,
                    "nearest_player_like": nearest_player_like,
                    "aimed": aimed,
                    "raw_aimed": ray_aim(max(CPVP_PLACE_RANGE + 1.8, CPVP_MELEE_RANGE + 1.0)),
                    "ignore_names": sorted(cpvp_state.get("ignore_names", set())),
                    "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                    "recent_player_history": cpvp_recent_nonignored_player_history()[:8],
                    "waiting_for_player_spawn": cpvp_should_wait_for_player_spawn(),
                    "temporary_rejects": {
                        str(entity_id): int(max(0.0, until - now) * 1000)
                        for entity_id, until in cpvp_state.get("temporarily_rejected_targets", {}).items()
                        if until > now
                    },
                    "max_vertical": PVE_MAX_TARGET_VERTICAL if cpvp_state.get("mode") == "pve" else CPVP_MAX_TARGET_VERTICAL,
                })
                #endregion
            return best

        def pve_track_chase(target_id, target_pos, dist):
            now = time.time()
            chase = cpvp_state.get("pve_chase") or {}
            if chase.get("target_id") != int(target_id):
                cpvp_state["pve_chase"] = {
                    "target_id": int(target_id),
                    "last_pos": list(target_pos),
                    "last_distance": float(dist),
                    "last_progress_time": now,
                }
                return True
            last_pos = chase.get("last_pos")
            target_moved = False
            if last_pos is not None:
                target_moved = math.sqrt(
                    (float(target_pos[0]) - float(last_pos[0])) ** 2
                    + (float(target_pos[1]) - float(last_pos[1])) ** 2
                    + (float(target_pos[2]) - float(last_pos[2])) ** 2
                ) > 0.35
            last_distance = float(chase.get("last_distance", dist))
            if target_moved or dist < last_distance - 0.35 or dist <= PVE_CHASE_STOP + 0.35:
                chase["last_pos"] = list(target_pos)
                chase["last_distance"] = float(dist)
                chase["last_progress_time"] = now
                cpvp_state["pve_chase"] = chase
                return True
            if now - float(chase.get("last_progress_time", now)) <= PVE_STUCK_SECONDS:
                return True
            cpvp_state.setdefault("temporarily_rejected_targets", {})[int(target_id)] = now + PVE_RETARGET_SECONDS
            clear_combat_chase("pve_chase_stuck", target_id)
            cpvp_log(f"PVE: 目标 {target_id} 追击无进展，重新选择目标", interval=0.0)
            agent_debug_log("H38,H39", "BotPythonBridge.py:pve_track_chase", "pve chase marked target temporarily unreachable", {
                "target": entity_debug_info(target_id) if int(target_id) in entities else {"entity_id": int(target_id)},
                "distance": dist,
                "last_distance": last_distance,
                "last_pos": last_pos,
                "target_pos": target_pos,
                "stuck_seconds": PVE_STUCK_SECONDS,
            })
            return False

        def pve_reject_target_temporarily(reason, target_id, detail=None):
            now = time.time()
            cpvp_state.setdefault("temporarily_rejected_targets", {})[int(target_id)] = now + PVE_RETARGET_SECONDS
            clear_combat_chase(reason, target_id)
            agent_debug_log("H38,H39", "BotPythonBridge.py:pve_reject_target_temporarily", "pve target temporarily rejected", {
                "reason": reason,
                "target": entity_debug_info(target_id) if int(target_id) in entities else {"entity_id": int(target_id)},
                "detail": detail or {},
            })

        """, """
        def cpvp_melee_attack(target_id):
            now = time.time()
            if now - cpvp_state["last_melee"] < 0.35:
                return False
            target_pos = entity_position(target_id)
            if target_pos is None or entity_distance_to_player(target_id) > CPVP_MELEE_RANGE:
                return False
            cpvp_select_weapon()
            look_at(target_pos[0], target_pos[1] + 1.0, target_pos[2])
            #region agent log
            agent_debug_log("H9", "BotPythonBridge.py:cpvp_melee_attack", "melee attack attempt", {
                "mode": cpvp_state.get("mode"),
                "target": entity_debug_info(target_id),
                "melee_range": CPVP_MELEE_RANGE,
            })
            #endregion
            client.attack(int(target_id))
            client.swing()
            cpvp_state["last_melee"] = now
            return True

        def cpvp_break_crystal(target_id):
            now = time.time()
            break_cooldown = 0.02 if cpvp_state.get("aggressive") else 0.08
            if now - cpvp_state["last_break"] < break_cooldown:
                return False
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return False
            best = None
            best_score = -1.0e9
            seen_crystals = 0
            rejected_range = 0
            rejected_target_distance = 0
            for entity_id, pos in list(entities.items()):
                if not is_crystal_entity(entity_id):
                    continue
                seen_crystals += 1
                self_dist = math.sqrt((pos[0] - player_pos[0]) ** 2 + (pos[1] - player_pos[1]) ** 2 + (pos[2] - player_pos[2]) ** 2)
                if self_dist > CPVP_BREAK_RANGE:
                    rejected_range += 1
                    continue
                target_dist = math.sqrt((pos[0] - target_pos[0]) ** 2 + (pos[1] - target_pos[1]) ** 2 + (pos[2] - target_pos[2]) ** 2)
                if target_dist > 7.0:
                    rejected_target_distance += 1
                    continue
                score = (7.0 - target_dist) - max(0.0, 3.0 - self_dist)
                if score > best_score:
                    best = int(entity_id)
                    best_score = score
            if best is None:
                now_log = time.time()
                if now_log - agent_debug["last_crystal"] >= 1.0:
                    agent_debug["last_crystal"] = now_log
                    #region agent log
                    agent_debug_log("H10", "BotPythonBridge.py:cpvp_break_crystal", "crystal break found no candidate", {
                        "mode": cpvp_state.get("mode"),
                        "target": entity_debug_info(target_id),
                        "seen_crystals": seen_crystals,
                        "rejected_range": rejected_range,
                        "rejected_target_distance": rejected_target_distance,
                        "break_range": CPVP_BREAK_RANGE,
                        "player_pos": player_pos,
                    })
                    #endregion
                return False
            pos = entities.get(best)
            if pos is not None:
                look_at(pos[0], pos[1] + 0.5, pos[2])
            #region agent log
            agent_debug_log("H9,H10", "BotPythonBridge.py:cpvp_break_crystal", "crystal attack attempt", {
                "mode": cpvp_state.get("mode"),
                "target": entity_debug_info(target_id),
                "crystal": entity_debug_info(best),
                "score": best_score,
                "seen_crystals": seen_crystals,
            })
            #endregion
            client.attack(best)
            client.swing()
            cpvp_state["last_break"] = now
            return True

        def cpvp_break_recently_placed_crystal(target_id):
            placed = cpvp_state.get("last_placed_crystal")
            if not placed:
                return False
            px, py, pz, placed_at = placed
            if time.time() - placed_at > 0.8:
                cpvp_state["last_placed_crystal"] = None
                return False
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return False
            best = None
            best_dist = 1.0e9
            for entity_id, pos in list(entities.items()):
                if not is_crystal_entity(entity_id):
                    continue
                player_dist = math.sqrt((pos[0] - player_pos[0]) ** 2 + (pos[1] - player_pos[1]) ** 2 + (pos[2] - player_pos[2]) ** 2)
                if player_dist > CPVP_BREAK_RANGE:
                    continue
                place_dist = math.sqrt((pos[0] - px) ** 2 + (pos[1] - py) ** 2 + (pos[2] - pz) ** 2)
                if place_dist < best_dist:
                    best = int(entity_id)
                    best_dist = place_dist
            if best is None or best_dist > 2.0:
                return False
            pos = entities.get(best)
            if pos is not None:
                look_at(pos[0], pos[1] + 0.5, pos[2])
            client.attack(best)
            client.swing()
            cpvp_state["last_break"] = time.time()
            cpvp_state["last_placed_crystal"] = None
            return True

        def cpvp_explosion_damage(explosion, target_pos, radius=12.0):
            dist = math.sqrt((explosion[0] - target_pos[0]) ** 2 + (explosion[1] - target_pos[1]) ** 2 + (explosion[2] - target_pos[2]) ** 2)
            if dist >= radius:
                return 0.0
            impact = 1.0 - dist / radius
            return max(0.0, (impact * impact + impact) / 2.0 * 7.0 * radius + 1.0)

        def cpvp_self_damage(explosion, player_pos, shielded=False, radius=12.0):
            dist = math.sqrt((explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2)
            if dist >= radius:
                return 0.0
            impact = 1.0 - dist / radius
            damage = (impact * impact + impact) / 2.0 * 7.0 * radius + 1.0
            return damage * (0.3 if shielded else 1.0)

        def cpvp_is_player_like_space(x, y, z):
            return is_passable(int(x), int(y), int(z)) and is_passable(int(x), int(y) + 1, int(z))

        def cpvp_block_entity_clear(x, y, z, target_id=None):
            for entity_id, pos in list(entities.items()):
                if target_id is not None and int(entity_id) == int(target_id):
                    continue
                if is_crystal_entity(entity_id):
                    continue
                if abs(pos[0] - (x + 0.5)) < 0.8 and abs(pos[1] - y) < 1.2 and abs(pos[2] - (z + 0.5)) < 0.8:
                    return False
            return True

        def cpvp_entity_clearance(x, y, z, target_id=None):
            best = 3.0
            for entity_id, pos in list(entities.items()):
                if target_id is not None and int(entity_id) == int(target_id):
                    continue
                if is_crystal_entity(entity_id):
                    continue
                dx = abs(float(pos[0]) - (int(x) + 0.5)) - 0.3
                dy = abs(float(pos[1]) - int(y)) - 0.9
                dz = abs(float(pos[2]) - (int(z) + 0.5)) - 0.3
                clearance = max(dx, dy, dz)
                best = min(best, clearance)
            return max(0.0, best)

        def cpvp_place_empty_block(x, y, z, selector, target_id=None):
            if not is_passable(x, y, z) or not cpvp_block_entity_clear(x, y, z, target_id):
                return False
            face = cpvp_find_place_face(x, y, z)
            if face is None:
                return False
            nx, ny, nz, click_face = face
            if not selector():
                return False
            look_at(x + 0.5, y + 0.5, z + 0.5)
            client.use_block(int(nx), int(ny), int(nz), face=int(click_face))
            client.swing()
            return True

        def cpvp_find_place_face(x, y, z):
            if is_solid_floor(x, y - 1, z):
                return (x, y - 1, z, 1)
            for nx, ny, nz, face in ((x, y, z - 1, 3), (x, y, z + 1, 2), (x + 1, y, z, 4), (x - 1, y, z, 5)):
                if is_solid_floor(nx, ny, nz):
                    return (nx, ny, nz, face)
            if is_solid_floor(x, y + 1, z):
                return (x, y + 1, z, 0)
            return None

        def cpvp_can_place_obsidian_at(x, y, z, target_id=None):
            return (
                is_passable(x, y, z)
                and is_passable(x, y + 1, z)
                and is_passable(x, y + 2, z)
                and cpvp_block_entity_clear(x, y, z, target_id)
                and cpvp_find_place_face(x, y, z) is not None
            )

        def cpvp_can_place_crystal(base):
            x, y, z = int(base[0]), int(base[1]), int(base[2])
            base_name = normalize_block_name(block_name(x, y, z))
            if base_name not in {"obsidian", "bedrock"}:
                return False
            return (
                is_passable(x, y + 1, z)
                and is_passable(x, y + 2, z)
                and cpvp_block_entity_clear(x, y + 1, z)
                and not cpvp_crystal_occupies_base(base)
            )

        def cpvp_crystal_occupies_base(base):
            bx, by, bz = int(base[0]), int(base[1]), int(base[2])
            expected = (bx + 0.5, by + 1.0, bz + 0.5)
            for entity_id, pos in list(entities.items()):
                if not is_crystal_entity(entity_id):
                    continue
                if (
                    abs(float(pos[0]) - expected[0]) < 0.9
                    and abs(float(pos[1]) - expected[1]) < 1.2
                    and abs(float(pos[2]) - expected[2]) < 0.9
                ):
                    return True
            return False

        def cpvp_recent_crystal_penalty(base):
            now = time.time()
            fresh = []
            penalty = 0.0
            bx, by, bz = int(base[0]), int(base[1]), int(base[2])
            for old_x, old_y, old_z, placed_at in cpvp_state.get("recent_crystal_bases", []):
                age = now - float(placed_at)
                if age > 0.9:
                    continue
                fresh.append((old_x, old_y, old_z, placed_at))
                if (int(old_x), int(old_y), int(old_z)) == (bx, by, bz):
                    penalty = max(penalty, 8.0 * (1.0 - age / 0.9))
            cpvp_state["recent_crystal_bases"] = fresh
            return penalty

        def cpvp_best_crystal_base(target_id):
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return None
            cache_key = cpvp_search_cache_key(target_id, target_pos, player_pos)
            cache_hit, cached = cpvp_cached_search(
                "crystal_base_cache",
                cache_key,
                0.20 if cpvp_state.get("aggressive") else 0.40
            )
            if cache_hit:
                return cached
            tx, ty, tz = target_pos
            player_block = (math.floor(player_pos[0]), math.floor(player_pos[1]), math.floor(player_pos[2]))
            target_block_y = math.floor(ty)
            place_range = int(math.ceil(CPVP_PLACE_RANGE))
            place_range_sq = CPVP_PLACE_RANGE * CPVP_PLACE_RANGE
            best = None
            best_score = -1.0e9
            best_debug = None
            for dx in range(-place_range, place_range + 1):
                for dz in range(-place_range, place_range + 1):
                    if dx * dx + dz * dz > (place_range + 1) * (place_range + 1):
                        continue
                    for dy in range(-5, 6):
                        base = (player_block[0] + dx, player_block[1] + dy, player_block[2] + dz)
                        if not cpvp_can_place_crystal(base):
                            continue
                        explosion = (base[0] + 0.5, base[1] + 1.0, base[2] + 0.5)
                        if (explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2 > place_range_sq:
                            continue
                        target_damage = cpvp_explosion_damage(explosion, target_pos)
                        shielded = player_block[1] == int(base[1])
                        self_damage = cpvp_self_damage(explosion, player_pos, shielded=shielded)
                        if cpvp_state.get("mode") == "cpvp":
                            if target_damage < CPVP_MIN_DAMAGE or self_damage > CPVP_MAX_SELF_DAMAGE:
                                continue
                            horizontal = math.sqrt((base[0] + 0.5 - tx) ** 2 + (base[2] + 0.5 - tz) ** 2)
                            y_level_bonus = 3.0 if player_block[1] == int(base[1]) else 0.0
                            below_target_bonus = 2.0 if int(base[1]) < target_block_y else 0.0
                            direct_bonus = 8.0 if int(base[1]) == target_block_y - 1 and horizontal < 1.0 else 0.0
                            proximity_bonus = max(0.0, 3.0 - horizontal)
                            base_center = (base[0] + 0.5, base[1] + 0.5, base[2] + 0.5)
                            bp_x = player_pos[0] - base_center[0]
                            bp_z = player_pos[2] - base_center[2]
                            bt_x = target_pos[0] - base_center[0]
                            bt_z = target_pos[2] - base_center[2]
                            bp_len = math.sqrt(bp_x * bp_x + bp_z * bp_z)
                            bt_len = math.sqrt(bt_x * bt_x + bt_z * bt_z)
                            angle_bonus = 0.0
                            if bp_len > 0.1 and bt_len > 0.1:
                                dot = (bp_x * bt_x + bp_z * bt_z) / (bp_len * bt_len)
                                angle_bonus = (1.0 - dot) * 3.0
                            clearance_bonus = min(2.0, cpvp_entity_clearance(base[0], base[1] + 1, base[2], target_id)) * 1.5
                            score = (
                                target_damage - self_damage * 0.5 + y_level_bonus + below_target_bonus
                                + direct_bonus + proximity_bonus + angle_bonus + clearance_bonus
                            ) - cpvp_recent_crystal_penalty(base)
                        else:
                            target_dist = math.sqrt((explosion[0] - tx) ** 2 + (explosion[1] - ty) ** 2 + (explosion[2] - tz) ** 2)
                            self_dist = math.sqrt((explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2)
                            if target_dist > 6.5 or self_dist < 2.0:
                                continue
                            score = (6.5 - target_dist) * 2.0 - max(0.0, 4.0 - self_dist)
                        if score > best_score:
                            best = base
                            best_score = score
                            best_debug = {
                                "source": "near_player",
                                "base": base,
                                "score": score,
                                "target_damage": target_damage,
                                "self_damage": self_damage,
                                "horizontal": horizontal if cpvp_state.get("mode") == "cpvp" else None,
                            }
            if best is not None:
                #region agent log
                agent_debug_log("H2", "BotPythonBridge.py:cpvp_best_crystal_base", "selected crystal base damage estimate", {
                    "target": entity_debug_info(target_id),
                    "player_pos": player_pos,
                    "best": best_debug,
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                return cpvp_store_cached_search("crystal_base_cache", cache_key, best)
            for data in query_blocks_raw(center=target_pos, radius=5, limit=512, solid=True, sort=False):
                base = (data["x"], data["y"], data["z"])
                if not cpvp_can_place_crystal(base):
                    continue
                explosion = (base[0] + 0.5, base[1] + 1.0, base[2] + 0.5)
                self_dist = math.sqrt((explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2)
                if self_dist > CPVP_PLACE_RANGE or self_dist < 2.0:
                    continue
                target_dist = math.sqrt((explosion[0] - tx) ** 2 + (explosion[1] - ty) ** 2 + (explosion[2] - tz) ** 2)
                if target_dist > 6.5:
                    continue
                target_damage = cpvp_explosion_damage(explosion, target_pos)
                shielded = math.floor(player_pos[1]) <= int(base[1])
                self_damage = cpvp_self_damage(explosion, player_pos, shielded=shielded)
                if cpvp_state.get("mode") == "cpvp":
                    if target_damage < CPVP_MIN_DAMAGE or self_damage > CPVP_MAX_SELF_DAMAGE:
                        continue
                    horizontal = math.sqrt((base[0] + 0.5 - tx) ** 2 + (base[2] + 0.5 - tz) ** 2)
                    below_bonus = 5.0 if int(base[1]) < math.floor(ty) else 0.0
                    direct_bonus = 8.0 if int(base[1]) == math.floor(ty) - 1 and horizontal < 1.0 else 0.0
                    proximity_bonus = max(0.0, 3.0 - horizontal)
                    score = target_damage - self_damage * 0.5 + below_bonus + direct_bonus + proximity_bonus - target_dist * 0.2 - cpvp_recent_crystal_penalty(base)
                else:
                    score = (6.5 - target_dist) * 2.0 - max(0.0, 4.0 - self_dist)
                if score > best_score:
                    best = base
                    best_score = score
                    best_debug = {
                        "source": "query_blocks",
                        "base": base,
                        "score": score,
                        "target_damage": target_damage,
                        "self_damage": self_damage,
                        "target_dist": target_dist,
                    }
            if best is not None:
                #region agent log
                agent_debug_log("H2", "BotPythonBridge.py:cpvp_best_crystal_base", "selected fallback crystal base damage estimate", {
                    "target": entity_debug_info(target_id),
                    "player_pos": player_pos,
                    "best": best_debug,
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
            return cpvp_store_cached_search("crystal_base_cache", cache_key, best)

        def cpvp_best_obsidian_pos(target_id):
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return None
            target_block = (math.floor(target_pos[0]), math.floor(target_pos[1]), math.floor(target_pos[2]))
            place_range = int(math.ceil(CPVP_PLACE_RANGE))
            place_range_sq = CPVP_PLACE_RANGE * CPVP_PLACE_RANGE
            best = None
            best_score = -1.0e9
            for dx in range(-place_range, place_range + 1):
                for dz in range(-place_range, place_range + 1):
                    if dx * dx + dz * dz > (place_range + 1) * (place_range + 1):
                        continue
                    for dy in range(-3, 1):
                        x = target_block[0] + dx
                        y = target_block[1] + dy
                        z = target_block[2] + dz
                        if not cpvp_can_place_obsidian_at(x, y, z, target_id):
                            continue
                        block_center = (x + 0.5, y + 0.5, z + 0.5)
                        if (block_center[0] - player_pos[0]) ** 2 + (block_center[1] - player_pos[1]) ** 2 + (block_center[2] - player_pos[2]) ** 2 > place_range_sq:
                            continue
                        explosion = (x + 0.5, y + 1.0, z + 0.5)
                        target_damage = cpvp_explosion_damage(explosion, target_pos)
                        shielded = math.floor(player_pos[1]) == y
                        self_damage = cpvp_self_damage(explosion, player_pos, shielded=shielded)
                        if cpvp_state.get("mode") == "cpvp" and (target_damage < CPVP_MIN_DAMAGE or self_damage > CPVP_MAX_SELF_DAMAGE):
                            continue
                        horizontal = math.sqrt((x + 0.5 - target_pos[0]) ** 2 + (z + 0.5 - target_pos[2]) ** 2)
                        below_bonus = 5.0 if y < target_block[1] else 0.0
                        direct_bonus = 8.0 if y == target_block[1] - 1 and horizontal < 1.0 else 0.0
                        proximity_bonus = max(0.0, 3.0 - horizontal)
                        bp_x = player_pos[0] - block_center[0]
                        bp_z = player_pos[2] - block_center[2]
                        bt_x = target_pos[0] - block_center[0]
                        bt_z = target_pos[2] - block_center[2]
                        bp_len = math.sqrt(bp_x * bp_x + bp_z * bp_z)
                        bt_len = math.sqrt(bt_x * bt_x + bt_z * bt_z)
                        angle_bonus = 0.0
                        if bp_len > 0.1 and bt_len > 0.1:
                            dot = (bp_x * bt_x + bp_z * bt_z) / (bp_len * bt_len)
                            angle_bonus = (1.0 - dot) * 3.0
                        clearance = cpvp_entity_clearance(x, y, z, target_id)
                        if clearance < 0.3:
                            continue
                        clearance_bonus = min(clearance, 2.0) * 2.5
                        score = (
                            target_damage - self_damage * 0.5 + below_bonus + direct_bonus
                            + proximity_bonus + angle_bonus + clearance_bonus
                        )
                        if score > best_score:
                            best_score = score
                            best = (x, y, z)
            return best

        def cpvp_place_crystal(target_id):
            now = time.time()
            place_cooldown = 0.06 if cpvp_state.get("aggressive") else 0.25
            if now - cpvp_state.get("last_crystal_place", 0.0) < place_cooldown:
                if now - agent_debug["last_crystal"] >= 1.0:
                    agent_debug["last_crystal"] = now
                    agent_debug_log("H11", "BotPythonBridge.py:cpvp_place_crystal", "crystal place skipped by cooldown", {
                        "target": entity_debug_info(target_id),
                        "cooldown": place_cooldown,
                        "since_last_crystal_place": now - cpvp_state.get("last_crystal_place", 0.0),
                        "since_last_block_place": now - cpvp_state.get("last_place", 0.0),
                    })
                return False
            base = cpvp_best_crystal_base(target_id)
            if base is None:
                if now - agent_debug["last_crystal"] >= 1.0:
                    agent_debug["last_crystal"] = now
                    agent_debug_log("H11", "BotPythonBridge.py:cpvp_place_crystal", "crystal place found no valid base", {
                        "target": entity_debug_info(target_id),
                        "player_pos": client.position,
                        "crystal_base_cache": cpvp_state.get("crystal_base_cache"),
                    })
                return False
            selected_by_name = cpvp_select_crystal()
            if not selected_by_name:
                return False
            look_at(base[0] + 0.5, base[1] + 1.0, base[2] + 0.5)
            #region agent log
            agent_debug_log("H11", "BotPythonBridge.py:cpvp_place_crystal", "crystal place use_block attempt", {
                "target": entity_debug_info(target_id),
                "base": base,
                "known_crystals": [entity_debug_info(entity_id) for entity_id in list(entities) if is_crystal_entity(entity_id)][:5],
                "has_use_block": hasattr(client, "use_block"),
                "selected_by_name": selected_by_name,
                "selected_item": selected_item_snapshot(),
            })
            #endregion
            client.use_block(int(base[0]), int(base[1]), int(base[2]), face=1)
            client.swing()
            cpvp_state["last_place"] = now
            cpvp_state["last_crystal_place"] = now
            cpvp_state["last_placed_crystal"] = (base[0] + 0.5, base[1] + 1.0, base[2] + 0.5, now)
            cpvp_state["recent_crystal_bases"] = [
                *cpvp_state.get("recent_crystal_bases", [])[-5:],
                (int(base[0]), int(base[1]), int(base[2]), now),
            ]
            #region agent log
            cursor_debug_log("H9,H10,H11", "BotPythonBridge.py:cpvp_place_crystal", "crystal placed", {
                "target": entity_debug_info(target_id),
                "base": base,
                "aggressive": cpvp_state.get("aggressive"),
                "place_cooldown": place_cooldown,
                "recent_crystal_bases": cpvp_state.get("recent_crystal_bases", []),
            })
            #endregion
            cpvp_break_recently_placed_crystal(target_id)
            return True

        def cpvp_try_place_obsidian(target_id):
            now = time.time()
            if now - cpvp_state["last_place"] < 0.5:
                return False
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return False
            if cpvp_state.get("mode") == "cpvp":
                best = cpvp_best_obsidian_pos(target_id)
                if best is not None:
                    placed = cpvp_place_empty_block(best[0], best[1], best[2], cpvp_select_obsidian, target_id=target_id)
                    if placed:
                        cpvp_state["last_place"] = now
                        cpvp_state["crystal_base_cache"] = {}
                    return placed
            tx, ty, tz = math.floor(target_pos[0]), math.floor(target_pos[1]), math.floor(target_pos[2])
            candidates = [
                (tx, ty - 1, tz),
                (tx + 1, ty - 1, tz),
                (tx - 1, ty - 1, tz),
                (tx, ty - 1, tz + 1),
                (tx, ty - 1, tz - 1),
            ]
            for x, y, z in candidates:
                if not is_passable(x, y, z):
                    continue
                if not is_solid_floor(x, y - 1, z):
                    continue
                dist = math.sqrt((x + 0.5 - player_pos[0]) ** 2 + (y + 0.5 - player_pos[1]) ** 2 + (z + 0.5 - player_pos[2]) ** 2)
                if dist > CPVP_PLACE_RANGE:
                    continue
                if not cpvp_select_obsidian():
                    return False
                look_at(x + 0.5, y - 0.5, z + 0.5)
                client.use_block(x, y - 1, z, face=1)
                client.swing()
                cpvp_state["last_place"] = now
                cpvp_state["crystal_base_cache"] = {}
                return True
            return False

        def cpvp_find_anchor_shield(anchor):
            player_pos = client.position
            if player_pos is None:
                return None
            ax, ay, az = anchor
            dx = 1 if player_pos[0] > ax + 0.5 else -1
            dz = 1 if player_pos[2] > az + 0.5 else -1
            for x, y, z in ((ax + dx, ay, az), (ax, ay, az + dz), (ax - dx, ay, az), (ax, ay, az - dz)):
                if is_passable(x, y, z) and cpvp_block_entity_clear(x, y, z):
                    return (x, y, z)
            return None

        def cpvp_best_anchor_pos(target_id):
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return None
            cache_key = cpvp_search_cache_key(target_id, target_pos, player_pos)
            cache_hit, cached = cpvp_cached_search(
                "anchor_pos_cache",
                cache_key,
                0.30 if cpvp_state.get("aggressive") else 0.50
            )
            if cache_hit:
                return cached
            tx, ty, tz = math.floor(target_pos[0]), math.floor(target_pos[1]), math.floor(target_pos[2])
            best = None
            best_score = -1.0e9
            checked = 0
            rejected_shape = 0
            rejected_range = 0
            rejected_damage = 0
            best_debug = None
            for x in range(tx - 4, tx + 5):
                for z in range(tz - 4, tz + 5):
                    for y in range(ty - 5, ty + 6):
                        checked += 1
                        if not is_passable(x, y, z) or not is_solid_floor(x, y - 1, z) or not cpvp_block_entity_clear(x, y, z):
                            rejected_shape += 1
                            continue
                        explosion = (x + 0.5, y + 0.5, z + 0.5)
                        self_dist = math.sqrt((explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2)
                        if self_dist > CPVP_PLACE_RANGE:
                            rejected_range += 1
                            continue
                        target_damage = cpvp_explosion_damage(explosion, target_pos, radius=10.0)
                        self_damage = cpvp_self_damage(explosion, player_pos, shielded=True, radius=10.0) * 0.67
                        if target_damage < CPVP_MIN_DAMAGE or self_damage > CPVP_MAX_SELF_DAMAGE:
                            rejected_damage += 1
                            continue
                        target_dist = math.sqrt((explosion[0] - target_pos[0]) ** 2 + (explosion[1] - target_pos[1]) ** 2 + (explosion[2] - target_pos[2]) ** 2)
                        below_bonus = 5.0 if y < ty else 0.0
                        direct_bonus = 8.0 if y == ty - 1 and abs(x + 0.5 - target_pos[0]) < 1.0 and abs(z + 0.5 - target_pos[2]) < 1.0 else 0.0
                        score = target_damage - self_damage * 0.5 + below_bonus + direct_bonus - target_dist * 0.3
                        if score > best_score:
                            best_score = score
                            best = (x, y, z)
                            best_debug = {
                                "anchor": best,
                                "score": score,
                                "target_damage": target_damage,
                                "self_damage": self_damage,
                                "target_dist": target_dist,
                            }
            now = time.time()
            if now - cpvp_state.get("last_anchor_candidate_log", 0.0) >= 1.0:
                cpvp_state["last_anchor_candidate_log"] = now
                #region agent log
                agent_debug_log("H1,H2", "BotPythonBridge.py:cpvp_best_anchor_pos", "anchor candidate search summary", {
                    "target": entity_debug_info(target_id),
                    "player_pos": player_pos,
                    "checked": checked,
                    "rejected_shape": rejected_shape,
                    "rejected_range": rejected_range,
                    "rejected_damage": rejected_damage,
                    "best": best_debug,
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
            if best is None:
                best = cpvp_fallback_anchor_pos(target_id)
            return cpvp_store_cached_search("anchor_pos_cache", cache_key, best)

        def cpvp_fallback_anchor_pos(target_id):
            target_pos = entity_position(target_id)
            player_pos = client.position
            if target_pos is None or player_pos is None:
                return None
            tx, ty, tz = math.floor(target_pos[0]), math.floor(target_pos[1]), math.floor(target_pos[2])
            candidates = [
                (tx, ty, tz),
                (tx + 1, ty, tz),
                (tx - 1, ty, tz),
                (tx, ty, tz + 1),
                (tx, ty, tz - 1),
                (tx + 1, ty - 1, tz),
                (tx - 1, ty - 1, tz),
                (tx, ty - 1, tz + 1),
                (tx, ty - 1, tz - 1),
            ]
            best = None
            best_score = -1.0e9
            for x, y, z in candidates:
                if not is_passable(x, y, z) or not is_solid_floor(x, y - 1, z) or not cpvp_block_entity_clear(x, y, z, target_id):
                    continue
                if cpvp_find_place_face(x, y, z) is None:
                    continue
                explosion = (x + 0.5, y + 0.5, z + 0.5)
                self_dist_sq = (explosion[0] - player_pos[0]) ** 2 + (explosion[1] - player_pos[1]) ** 2 + (explosion[2] - player_pos[2]) ** 2
                if self_dist_sq > CPVP_PLACE_RANGE * CPVP_PLACE_RANGE:
                    continue
                target_damage = cpvp_explosion_damage(explosion, target_pos, radius=10.0)
                self_damage = cpvp_self_damage(explosion, player_pos, shielded=True, radius=10.0) * 0.67
                if self_damage > CPVP_MAX_SELF_DAMAGE:
                    continue
                score = target_damage - self_damage * 0.5 - math.sqrt((explosion[0] - target_pos[0]) ** 2 + (explosion[2] - target_pos[2]) ** 2) * 0.4
                if score > best_score:
                    best_score = score
                    best = (x, y, z)
            if best is not None:
                #region agent log
                cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_fallback_anchor_pos", "fallback anchor candidate selected", {
                    "target": entity_debug_info(target_id),
                    "anchor": best,
                    "score": best_score,
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
            return best

        def cpvp_block_snapshot(x, y, z):
            try:
                info = client.get_block_info(int(x), int(y), int(z))
                state_id = client.get_block(int(x), int(y), int(z)) if hasattr(client, "get_block") else None
                return {
                    "name": getattr(info, "name", None) if info is not None else None,
                    "state_id": None if state_id is None else int(state_id),
                }
            except Exception as exc:
                return {"name": None, "state_id": None, "error": repr(exc)}

        def cpvp_anchor_cache_state(anchor):
            if anchor is None:
                return {"name": None, "state_id": None}
            return cpvp_block_snapshot(anchor[0], anchor[1], anchor[2])

        def cpvp_cached_anchor_still_present(anchor):
            snapshot = cpvp_anchor_cache_state(anchor)
            name = normalize_block_name(snapshot.get("name"))
            if name is None:
                return True
            return name == "respawn_anchor"

        def cpvp_anchor_confirmed(anchor):
            snapshot = cpvp_anchor_cache_state(anchor)
            return normalize_block_name(snapshot.get("name")) == "respawn_anchor"

        def cpvp_anchor_interact_face(anchor):
            player_pos = client.position
            if player_pos is None or anchor is None:
                return 1
            ax, ay, az = anchor
            dx = float(player_pos[0]) - (float(ax) + 0.5)
            dz = float(player_pos[2]) - (float(az) + 0.5)
            if abs(dx) > abs(dz):
                return 5 if dx > 0.0 else 4
            return 3 if dz > 0.0 else 2

        def cpvp_anchor_step(target_id):
            if cpvp_state["anchor_wait"] > 0:
                cpvp_state["anchor_wait"] -= 1
                return False
            state = cpvp_state["anchor_state"]
            if state == 0:
                if not cpvp_anchor_materials_available():
                    #region agent log
                    cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor skipped because materials are unavailable", {
                        "target": entity_debug_info(target_id),
                        "hotbar": compact_hotbar_snapshot(),
                        "aggressive": cpvp_state.get("aggressive"),
                    })
                    #endregion
                    return False
                anchor = cpvp_best_anchor_pos(target_id)
                if anchor is None:
                    #region agent log
                    cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor skipped because no placement was found", {
                        "target": entity_debug_info(target_id),
                        "aggressive": cpvp_state.get("aggressive"),
                    })
                    #endregion
                    return False
                cpvp_state["anchor_pos"] = anchor
                cpvp_state["anchor_shield"] = cpvp_find_anchor_shield(anchor)
                cpvp_state["anchor_state"] = 1 if cpvp_state["anchor_shield"] is not None else 2
                #region agent log
                cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor opening sequence started", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "shield": cpvp_state["anchor_shield"],
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                return True
            if state == 1:
                shield = cpvp_state["anchor_shield"]
                cpvp_state["anchor_state"] = 2
                if shield is not None and cpvp_place_empty_block(shield[0], shield[1], shield[2], cpvp_select_obsidian):
                    #region agent log
                    agent_debug_log("H12", "BotPythonBridge.py:cpvp_anchor_step", "anchor shield place attempt", {
                        "target": entity_debug_info(target_id),
                        "anchor": cpvp_state["anchor_pos"],
                        "shield": shield,
                    })
                    #endregion
                    cpvp_state["anchor_wait"] = 0 if cpvp_state.get("aggressive") else 2
                    return True
            if state == 2:
                anchor = cpvp_state["anchor_pos"]
                if anchor is None or not cpvp_place_empty_block(anchor[0], anchor[1], anchor[2], cpvp_select_anchor):
                    cpvp_state["anchor_state"] = 0
                    cpvp_state["anchor_detonate_attempts"] = 0
                    cpvp_state["anchor_confirm_wait"] = 0
                    return False
                cpvp_state["anchor_state"] = 3
                cpvp_state["anchor_detonate_attempts"] = 0
                cpvp_state["anchor_confirm_wait"] = 0
                cpvp_state["anchor_wait"] = 1 if cpvp_state.get("aggressive") else 2
                #region agent log
                cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor block place attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "selected_item": selected_item_snapshot(),
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                #region agent log
                agent_debug_log("H12", "BotPythonBridge.py:cpvp_anchor_step", "anchor block place attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "has_use_block": hasattr(client, "use_block"),
                })
                #endregion
                return True
            if state == 3:
                anchor = cpvp_state["anchor_pos"]
                if anchor is None:
                    cpvp_state["anchor_state"] = 0
                    return False
                if not cpvp_anchor_confirmed(anchor):
                    cpvp_state["anchor_confirm_wait"] = int(cpvp_state.get("anchor_confirm_wait", 0)) + 1
                    #region agent log
                    agent_debug_log("H12,H41", "BotPythonBridge.py:cpvp_anchor_step", "waiting for respawn anchor block before charging", {
                        "target": entity_debug_info(target_id),
                        "anchor": anchor,
                        "anchor_cache": cpvp_anchor_cache_state(anchor),
                        "confirm_wait": cpvp_state["anchor_confirm_wait"],
                    })
                    #endregion
                    if cpvp_state["anchor_confirm_wait"] >= 5:
                        cpvp_state["anchor_state"] = 0
                        cpvp_state["anchor_pos"] = None
                        cpvp_state["anchor_shield"] = None
                        cpvp_state["anchor_detonate_attempts"] = 0
                        cpvp_state["anchor_confirm_wait"] = 0
                        return False
                    cpvp_state["anchor_wait"] = 1
                    return True
                cpvp_state["anchor_confirm_wait"] = 0
                if not cpvp_select_glowstone():
                    cpvp_state["anchor_state"] = 0
                    cpvp_state["anchor_pos"] = None
                    cpvp_state["anchor_shield"] = None
                    cpvp_state["anchor_detonate_attempts"] = 0
                    cpvp_state["anchor_confirm_wait"] = 0
                    return False
                look_at(anchor[0] + 0.5, anchor[1] + 0.5, anchor[2] + 0.5)
                #region agent log
                cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor charge use_block attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "selected_item": selected_item_snapshot(),
                    "anchor_cache": cpvp_anchor_cache_state(anchor),
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                #region agent log
                agent_debug_log("H12", "BotPythonBridge.py:cpvp_anchor_step", "anchor charge use_block attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "has_use_block": hasattr(client, "use_block"),
                    "selected_item": selected_item_snapshot(),
                    "anchor_cache": cpvp_anchor_cache_state(anchor),
                })
                #endregion
                client.use_block(anchor[0], anchor[1], anchor[2], face=cpvp_anchor_interact_face(anchor))
                client.swing()
                cpvp_state["anchor_state"] = 4
                cpvp_state["anchor_detonate_attempts"] = 0
                cpvp_state["anchor_wait"] = 1 if cpvp_state.get("aggressive") else 2
                return True
            if state == 4:
                anchor = cpvp_state["anchor_pos"]
                if anchor is None:
                    cpvp_state["anchor_state"] = 0
                    cpvp_state["anchor_detonate_attempts"] = 0
                    return False
                if not cpvp_anchor_confirmed(anchor):
                    #region agent log
                    agent_debug_log("H12,H41", "BotPythonBridge.py:cpvp_anchor_step", "detonate skipped because anchor block is not confirmed", {
                        "target": entity_debug_info(target_id),
                        "anchor": anchor,
                        "anchor_cache": cpvp_anchor_cache_state(anchor),
                    })
                    #endregion
                    cpvp_state["anchor_state"] = 0
                    cpvp_state["anchor_pos"] = None
                    cpvp_state["anchor_shield"] = None
                    cpvp_state["anchor_detonate_attempts"] = 0
                    cpvp_state["anchor_confirm_wait"] = 0
                    return False
                if int(cpvp_state.get("anchor_detonate_attempts", 0)) > 0 and not cpvp_cached_anchor_still_present(anchor):
                    #region agent log
                    agent_debug_log("H12,H40", "BotPythonBridge.py:cpvp_anchor_step", "anchor cache no longer contains respawn anchor before detonate", {
                        "target": entity_debug_info(target_id),
                        "anchor": anchor,
                        "anchor_cache": cpvp_anchor_cache_state(anchor),
                    })
                    #endregion
                    cpvp_state["anchor_state"] = 0
                    cpvp_state["anchor_pos"] = None
                    cpvp_state["anchor_shield"] = None
                    cpvp_state["anchor_detonate_attempts"] = 0
                    cpvp_state["anchor_confirm_wait"] = 0
                    return False
                selected_detonator = cpvp_select_weapon()
                look_at(anchor[0] + 0.5, anchor[1] + 0.5, anchor[2] + 0.5)
                #region agent log
                cursor_debug_log("H12,H40,H41", "BotPythonBridge.py:cpvp_anchor_step", "anchor detonate use_block attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "selected_detonator": selected_detonator,
                    "selected_item": selected_item_snapshot(),
                    "anchor_cache": cpvp_anchor_cache_state(anchor),
                    "attempt": int(cpvp_state.get("anchor_detonate_attempts", 0)) + 1,
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                #region agent log
                agent_debug_log("H12,H40", "BotPythonBridge.py:cpvp_anchor_step", "anchor detonate use_block attempt", {
                    "target": entity_debug_info(target_id),
                    "anchor": anchor,
                    "has_use_block": hasattr(client, "use_block"),
                    "selected_detonator": selected_detonator,
                    "selected_item": selected_item_snapshot(),
                    "anchor_cache": cpvp_anchor_cache_state(anchor),
                    "attempt": int(cpvp_state.get("anchor_detonate_attempts", 0)) + 1,
                })
                #endregion
                client.use_block(anchor[0], anchor[1], anchor[2], face=cpvp_anchor_interact_face(anchor))
                client.swing()
                cpvp_state["anchor_detonate_attempts"] = int(cpvp_state.get("anchor_detonate_attempts", 0)) + 1
                if cpvp_state["anchor_detonate_attempts"] < 3:
                    cpvp_state["anchor_state"] = 4
                    cpvp_state["anchor_wait"] = 1
                    return True
                cpvp_state["anchor_state"] = 0
                cpvp_state["anchor_pos"] = None
                cpvp_state["anchor_shield"] = None
                cpvp_state["anchor_detonate_attempts"] = 0
                cpvp_state["anchor_confirm_wait"] = 0
                cpvp_state["anchor_wait"] = 2 if cpvp_state.get("aggressive") else 10
                cpvp_state["anchor_opening_attempted"] = True
                return True
            cpvp_state["anchor_state"] = 0
            cpvp_state["anchor_detonate_attempts"] = 0
            cpvp_state["anchor_confirm_wait"] = 0
            return False

        def pve_step():
            if not cpvp_state["enabled"]:
                return False
            target_id = cpvp_choose_target()
            if target_id is None:
                reset_navigation_state(clear_follow=False, reason="pve_no_target")
                cpvp_log("PVE: 没有可攻击目标")
                physics_idle_tick("pve_no_target")
                return True
            target_pos = entity_position(target_id)
            if target_pos is None:
                clear_combat_chase("pve_target_missing_position", target_id)
                return True
            dist = entity_distance_to_player(target_id)
            meta = entity_meta.get(int(target_id), {})
            if meta.get("dead"):
                pve_reject_target_temporarily("pve_target_dead", target_id)
                cpvp_log(f"PVE: 目标 {target_id} 已死亡，重新选择目标", interval=0.0)
                return True
            if dist > CPVP_TARGET_RANGE + 3.0:
                pve_reject_target_temporarily("pve_target_distance_abnormal", target_id, {"distance": dist})
                cpvp_log(f"PVE: 目标 {target_id} 距离异常，重新选择目标", interval=0.0)
                return True
            if dist > PVE_CHASE_STOP:
                age = entity_position_age(target_id)
                chase = cpvp_state.get("pve_chase") or {}
                last_progress_age = time.time() - float(chase.get("last_progress_time", time.time()))
                if (
                    age is not None
                    and age > PVE_STALE_POSITION_SECONDS
                    and chase.get("target_id") == int(target_id)
                    and last_progress_age > PVE_STUCK_SECONDS
                ):
                    pve_reject_target_temporarily("pve_target_position_stale", target_id, {"position_age": age, "distance": dist})
                    cpvp_log(f"PVE: 目标 {target_id} 位置长时间未更新，重新选择目标", interval=0.0)
                    return True
                if not pve_track_chase(target_id, target_pos, dist):
                    return True
                follow_step(target_pos[0], target_pos[1], target_pos[2], PVE_CHASE_STOP)
                cpvp_log(f"PVE: 追击实体 {target_id} 距离 {dist:.1f}", interval=2.0)
                return True
            reset_navigation_state(clear_follow=False, reason="pve_target_in_range", entity_id=target_id)
            physics_idle_tick("pve_target_in_range")
            did_melee = cpvp_melee_attack(target_id)
            if not did_melee and cpvp_break_crystal(target_id):
                return True
            if cpvp_place_crystal(target_id):
                return True
            cpvp_try_place_obsidian(target_id)
            return True

        def cpvp_step():
            if not cpvp_state["enabled"]:
                return False
            if cpvp_state.get("mode") == "pve":
                return pve_step()
            target_id = cpvp_choose_target()
            if target_id is None:
                rejects = cpvp_state.get("last_reject_counts", {})
                if cpvp_should_wait_for_player_spawn():
                    cpvp_log("CPVP: 等待玩家实体生成，保留已知玩家UUID历史用于恢复目标")
                elif rejects.get("waiting_player_position", 0) > 0:
                    cpvp_log("CPVP: 等待服务器同步本机位置后再选择玩家目标")
                elif rejects.get("unknown_player_name_wait", 0) > 0:
                    samples = cpvp_state.get("last_reject_samples", {}).get("unknown_player_name_wait", [])
                    wait_ms = max((int(sample.get("unknown_name_wait_ms") or 0) for sample in samples), default=0)
                    cpvp_log(f"CPVP: 等待玩家名解析 {wait_ms}ms，超时后会攻击非忽略UUID目标")
                else:
                    cpvp_log("CPVP: 没有已识别玩家目标")
                physics_idle_tick("cpvp_no_target")
                return True
            target_pos = entity_position(target_id)
            if target_pos is None:
                cpvp_state["target_id"] = None
                return True
            dist = entity_distance_to_player(target_id)
            if dist > CPVP_PLACE_RANGE + 1.8:
                follow_step(target_pos[0], target_pos[1], target_pos[2], CPVP_CHASE_STOP)
                cpvp_log(f"CPVP: 接近玩家 {target_id} 距离 {dist:.1f}", interval=2.0)
                return True
            if dist > CPVP_MELEE_RANGE:
                follow_step(target_pos[0], target_pos[1], target_pos[2], CPVP_MELEE_RANGE * 0.9)
                cpvp_log(f"CPVP: 贴近玩家 {target_id} 距离 {dist:.1f}", interval=2.0)
            else:
                reset_navigation_state(clear_follow=False, reason="cpvp_target_in_range", entity_id=target_id)
                physics_idle_tick("cpvp_target_in_range")
            if cpvp_break_crystal(target_id):
                return True
            if cpvp_break_recently_placed_crystal(target_id):
                return True
            if cpvp_state.get("anchor_state", 0) != 0:
                #region agent log
                agent_debug_log("H1,H12", "BotPythonBridge.py:cpvp_step", "continuing active anchor sequence before other placement", {
                    "target": entity_debug_info(target_id),
                    "distance": dist,
                    "anchor_state": cpvp_state.get("anchor_state"),
                    "anchor_pos": cpvp_state.get("anchor_pos"),
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                if cpvp_anchor_step(target_id):
                    return True
            if not cpvp_state.get("anchor_opening_attempted", False):
                if cpvp_anchor_step(target_id):
                    return True
                cpvp_state["anchor_opening_attempted"] = True
            if cpvp_state.get("aggressive") and cpvp_anchor_step(target_id):
                return True
            if cpvp_place_crystal(target_id):
                return True
            if cpvp_try_place_obsidian(target_id):
                #region agent log
                agent_debug_log("H1", "BotPythonBridge.py:cpvp_step", "obsidian step ran before anchor step", {
                    "target": entity_debug_info(target_id),
                    "distance": dist,
                    "anchor_state": cpvp_state.get("anchor_state"),
                    "aggressive": cpvp_state.get("aggressive"),
                })
                #endregion
                return True
            #region agent log
            agent_debug_log("H1", "BotPythonBridge.py:cpvp_step", "reached anchor step in cpvp action order", {
                "target": entity_debug_info(target_id),
                "distance": dist,
                "anchor_state": cpvp_state.get("anchor_state"),
                "aggressive": cpvp_state.get("aggressive"),
            })
            #endregion
            if cpvp_anchor_step(target_id):
                return True
            cpvp_melee_attack(target_id)
            cpvp_log("CPVP: 等待可用水晶/重生锚位置", interval=2.0)
            return True

        """, """
        def start_cpvp(ignore_text="", mode="cpvp", aggressive=False):
            raw_names = [part.strip() for part in str(ignore_text or "").split() if part.strip()]
            names = {part.lower() for part in raw_names}
            if any(part.lower() in {"aggressive", "aggro"} or part == "激进" for part in raw_names):
                aggressive = True
                raw_names = [part for part in raw_names if part.lower() not in {"aggressive", "aggro"} and part != "激进"]
                names = {part.lower() for part in raw_names}
            ignore_uuids = set()
            for part in raw_names:
                try:
                    ignore_uuids.add(str(uuid.UUID(part)))
                except Exception:
                    pass
                try:
                    ignore_uuids.add(offline_player_uuid(part))
                    ignore_uuids.add(offline_player_uuid(part.lower()))
                except Exception:
                    pass
            cpvp_state["enabled"] = True
            cpvp_state["mode"] = str(mode or "cpvp")
            cpvp_state["start_time"] = time.time()
            cpvp_state["aggressive"] = bool(aggressive)
            cpvp_state["ignore_names"] = names
            cpvp_state["ignore_uuids"] = ignore_uuids
            refresh_ignore_uuids()
            combat_controller.start(aggressive=bool(aggressive), ignored_uuids=set(cpvp_state["ignore_uuids"]))
            cpvp_state["target_id"] = None
            cpvp_state["warned_items"] = set()
            cpvp_state["anchor_state"] = 0
            cpvp_state["anchor_pos"] = None
            cpvp_state["anchor_shield"] = None
            cpvp_state["anchor_wait"] = 0
            cpvp_state["last_placed_crystal"] = None
            cpvp_state["pve_chase"] = {}
            cpvp_state["temporarily_rejected_targets"] = {}
            cpvp_state["last_reject_counts"] = {}
            cpvp_state["last_reject_samples"] = {}
            cpvp_state["crystal_base_cache"] = {}
            cpvp_state["anchor_pos_cache"] = {}
            cpvp_state["recent_crystal_bases"] = []
            cpvp_state["anchor_opening_attempted"] = False
            reset_navigation_state(clear_follow=False, reason="combat_start")
            label = "PVE" if cpvp_state["mode"] == "pve" else "CPVP"
            #region agent log
            cursor_debug_log("H1,H2,H3,H4,H5", "BotPythonBridge.py:start_cpvp", "CPVP start candidate snapshot", {
                "host": host,
                "port": port,
                "username": username,
                "mode": cpvp_state["mode"],
                "aggressive": cpvp_state["aggressive"],
                "ignore_text": str(ignore_text or ""),
                "ignore_names": sorted(names),
                "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                "known_player_names": dict(list(player_names_by_uuid.items())[:16]),
                "player_uuid_history": dict(list(player_uuid_history.items())[:16]),
                "client_position": client.position,
                "awaiting_play_position": sync_state.get("awaiting_play_position"),
                "entity_count": len(entities),
                "entities": [entity_debug_info(entity_id) for entity_id in list(entities)[:16]],
                "player_candidates": [entity_debug_info(entity_id) for entity_id in list(entities) if cpvp_target_is_player(entity_id)][:16],
            })
            #endregion
            #region agent log
            agent_debug_log("H13,H14,H15,H16", "BotPythonBridge.py:start_cpvp", "combat start player candidate snapshot", {
                "mode": cpvp_state["mode"],
                "ignore_text": str(ignore_text or ""),
                "ignore_names": sorted(names),
                "ignore_uuids": sorted(cpvp_state.get("ignore_uuids", set())),
                "known_player_names": dict(list(player_names_by_uuid.items())[:8]),
                "player_uuid_history": dict(list(player_uuid_history.items())[:8]),
                "live_players": [
                    entity_debug_info(entity_id)
                    for entity_id in list(entities)
                    if entity_meta.get(int(entity_id), {}).get("entity_type") == 155
                ],
                "player_pos": client.position,
                "player_candidates": [
                    entity_debug_info(entity_id)
                    for entity_id in list(entities)
                    if cpvp_target_is_player(entity_id)
                ],
            })
            #endregion
            emit("message", message=label + "已开启" + ("（激进）" if cpvp_state["aggressive"] else "") + (f"，忽略: {', '.join(sorted(names))}" if names else ""))

        def stop_cpvp():
            cpvp_state["enabled"] = False
            cpvp_state["target_id"] = None
            combat_controller.stop()
            cpvp_state["ignore_uuids"] = set()
            cpvp_state["anchor_state"] = 0
            cpvp_state["anchor_pos"] = None
            cpvp_state["anchor_shield"] = None
            cpvp_state["anchor_wait"] = 0
            cpvp_state["aggressive"] = False
            cpvp_state["last_placed_crystal"] = None
            cpvp_state["pve_chase"] = {}
            cpvp_state["temporarily_rejected_targets"] = {}
            cpvp_state["last_reject_counts"] = {}
            cpvp_state["last_reject_samples"] = {}
            cpvp_state["crystal_base_cache"] = {}
            cpvp_state["anchor_pos_cache"] = {}
            reset_navigation_state(clear_follow=False, reason="combat_stop")
            emit("message", message="战斗任务已停止")

        class NoneApi:
            @property
            def pos(self):
                return None

            def look_at(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

            def use_block(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

            def dig_start(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

            def dig_stop(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

            def attack_entity(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

            def interact_entity(self, *args, **kwargs):
                raise RuntimeError("query predicate object is detached")

        class MovementApi:
            def __init__(self, root):
                self.root = root

            def __call__(self):
                return BotFunctionApi.movement(self.root)

            def status(self):
                return self()

            def set_speed(self, speed=None, walk=None, fly=None):
                return self.root.set_speed(speed=speed, walk=walk, fly=fly)

            def speed(self):
                return self.root.speed()

            def goto(self, x, y=None, z=None, stop=0.45):
                x, y, z = coerce_xyz(x, y, z)
                self.root.goto(x, y, z, stop=stop)

            def follow(self, x, y=None, z=None, stop=3.0):
                x, y, z = coerce_xyz(x, y, z)
                self.root.follow_to(x, y, z, stop=stop)

            def move_to(self, x, y=None, z=None, on_ground=True):
                x, y, z = coerce_xyz(x, y, z)
                return self.root.move_to(x, y, z, on_ground=on_ground)

            def fly_to(self, x, y=None, z=None):
                x, y, z = coerce_xyz(x, y, z)
                self.root.fly_to(x, y, z)

            def allow_fly(self, enabled=True):
                self.root.allow_fly(enabled)

            def set_physics(self, enabled=True):
                self.root.set_physics(enabled)

            def stop(self):
                self.root.stop()

            def clear(self):
                self.root.clear_task()

        class InventoryApi:
            def __init__(self, root):
                self.root = root
                self.hotbar = HotbarView(root)

            def __call__(self):
                return BotFunctionApi.inventory(self.root)

            def snapshot(self):
                return self()

            def main(self):
                return [Item(item) for item in self.root.main_inventory()]

            def container(self):
                return [Item(item) for item in self.root.container()]

            def selected(self):
                return Item(self.root.selected_item())

            def offhand(self):
                return Item(self.root.offhand_item())

            def request(self):
                self.root.request_inventory()

        class HotbarView:
            def __init__(self, root):
                self.root = root

            def __call__(self):
                return [Item(item) for item in self.root.hotbar()]

            def __getitem__(self, slot):
                return Item(self.root.hotbar_slot(int(slot)))

            def select(self, slot):
                self.root.slot(int(slot))

        class WindowApi:
            def __init__(self, root):
                self.root = root

            def __call__(self):
                return self.root.current_window()

            def click(self, slot, button=0, mode=0):
                self.root.click_container(slot, button=button, mode=mode)

            def quick_move(self, slot):
                self.root.quick_move(slot)

            def move(self, source_slot, target_slot):
                self.root.move_slot(source_slot, target_slot)

            def swap(self, slot, hotbar_slot):
                self.root.swap_with_hotbar(slot, hotbar_slot)

            def drop(self, slot, entire_stack=False):
                self.root.drop_window_slot(slot, entire_stack=entire_stack)

            def close(self):
                self.root.close_container()

        class WorldApi:
            def __init__(self, root):
                self.root = root

            def block(self, x, y=None, z=None):
                x, y, z = coerce_xyz(x, y, z)
                return Block.from_dict(self.root, self.root.block(x, y, z))

            def block_name(self, x, y=None, z=None):
                x, y, z = coerce_xyz(x, y, z)
                return self.root.block_name(x, y, z)

            def find_blocks(self, block, radius=8):
                return [Position(self.root, *pos) for pos in self.root.find_blocks(block, radius=radius)]

            def nearby(self, radius=4):
                return [{"position": Position(self.root, *entry["position"]), "state_id": entry["state_id"]} for entry in self.root.nearby_blocks(radius=radius)]

            def query(self, name=None, center=None, radius=8, limit=256, predicate=None, sort=True, passable=None, solid=None, min_radius=0.0):
                results = []
                for data in query_blocks_raw(name=name, center=center, radius=radius, limit=None, predicate=None, sort=sort, passable=passable, solid=solid, min_radius=min_radius):
                    block = Block(self.root, data["x"], data["y"], data["z"], data["name"], data["state_id"])
                    if predicate is not None and not predicate(block):
                        continue
                    results.append(block)
                    if limit is not None and len(results) >= int(limit):
                        break
                return results

            def around(self, center=None, radius=4, limit=256):
                return self.query(center=center, radius=radius, limit=limit)

            def chunk_loaded(self, chunk_x, chunk_z):
                return self.root.is_chunk_loaded(chunk_x, chunk_z)

            def nearest(self, name=None, center=None, radius=8, predicate=None, passable=None, solid=None, min_radius=0.0):
                results = self.query(name=name, center=center, radius=radius, limit=1, predicate=predicate, passable=passable, solid=solid, min_radius=min_radius)
                return results[0] if results else None

            def first(self, *args, **kwargs):
                return self.nearest(*args, **kwargs)

            def find(self, name, radius=8, limit=256, center=None):
                return self.query(name=name, center=center, radius=radius, limit=limit)

            def passable(self, center=None, radius=4, limit=256):
                return self.query(center=center, radius=radius, limit=limit, passable=True)

            def solid(self, center=None, radius=4, limit=256):
                return self.query(center=center, radius=radius, limit=limit, solid=True)

            def is_passable(self, x, y=None, z=None):
                x, y, z = coerce_xyz(x, y, z)
                return is_passable(int(x), int(y), int(z))

            def is_solid(self, x, y=None, z=None):
                x, y, z = coerce_xyz(x, y, z)
                return is_solid_floor(int(x), int(y), int(z))

        class EntitiesApi:
            def __init__(self, root):
                self.root = root

            def __call__(self):
                return BotFunctionApi.entities(self.root)

            def all(self):
                return [Entity(self.root, entity_id, pos) for entity_id, pos in self().items()]

            def by_id(self, entity_id):
                pos = self().get(int(entity_id))
                return None if pos is None else Entity(self.root, entity_id, pos)

            def nearest(self, max_range=64.0, name=None, entity_type=None, predicate=None):
                if name is None and entity_type is None and predicate is None:
                    data = self.root.nearest_entity(max_range=max_range)
                else:
                    matches = self.query(radius=max_range, limit=1, name=name, entity_type=entity_type, predicate=predicate)
                    data = None if not matches else {"entity_id": matches[0].entity_id, "position": tuple(matches[0].position), "distance": matches[0].distance}
                if data is None:
                    return None
                return Entity(self.root, data["entity_id"], data["position"])

            def query(self, center=None, radius=64.0, limit=None, predicate=None, sort=True, name=None, entity_type=None, uuid=None, min_radius=0.0):
                results = []
                for data in query_entities_raw(center=center, radius=radius, limit=None, predicate=None, sort=sort, name=name, entity_type=entity_type, uuid=uuid, min_radius=min_radius):
                    entity = Entity(self.root, data["entity_id"], data["position"], data)
                    if predicate is not None and not predicate(entity):
                        continue
                    results.append(entity)
                    if limit is not None and len(results) >= int(limit):
                        break
                return results

            def around(self, center=None, radius=64.0, limit=None):
                return self.query(center=center, radius=radius, limit=limit)

            def first(self, *args, **kwargs):
                kwargs = dict(kwargs)
                kwargs["limit"] = 1
                matches = self.query(*args, **kwargs)
                return matches[0] if matches else None

            def named(self, name, radius=64.0, limit=None, center=None):
                return self.query(center=center, radius=radius, limit=limit, name=name)

            def by_type(self, entity_type, radius=64.0, limit=None, center=None):
                return self.query(center=center, radius=radius, limit=limit, entity_type=entity_type)

            def players(self, radius=64.0, limit=None, center=None):
                return self.query(center=center, radius=radius, limit=limit, predicate=lambda entity: bool(entity.name))

            def attack(self, entity):
                self.root.attack_entity(coerce_entity_id(entity))

            def interact(self, entity):
                self.root.interact_entity(coerce_entity_id(entity))

        class ItemApi:
            def __init__(self, root):
                self.root = root

            def use(self):
                self.root.use()

            def use_once(self):
                self.root.use_once()

            def throw(self):
                self.root.throw_item()

            def start_use(self):
                self.root.start_use()

            def hold(self, seconds=1.0):
                self.root.hold_use(seconds=seconds)

            def charge(self, ticks=20):
                self.root.charge_item(ticks=ticks)

            def release(self):
                self.root.release_use()

        class ChatApi:
            def __init__(self, root):
                self.root = root

            def __call__(self, message):
                return BotFunctionApi.chat(self.root, message)

            def say(self, message):
                return BotFunctionApi.chat(self.root, message)

            def command(self, command):
                return BotFunctionApi.command(self.root, command)

        class BotFunctionApi:
            def __init__(self):
                self.movement = MovementApi(self)
                self.inventory = InventoryApi(self)
                self.window = WindowApi(self)
                self.world = WorldApi(self)
                self.entities = EntitiesApi(self)
                self.item = ItemApi(self)
                self.chat = ChatApi(self)

            @property
            def pos(self):
                pos = self.position()
                return None if pos is None else Position(self, *pos)

            @property
            def rot(self):
                return self.rotation()

            def position(self):
                with lock:
                    return client.position

            def rotation(self):
                with lock:
                    return client.rotation

            def health(self):
                with lock:
                    return client.health

            def state(self):
                with lock:
                    snapshot = build_inventory_snapshot()
                    return {
                        **state(),
                        "connection_state": str(getattr(getattr(client.connection, "state", ""), "value", getattr(client.connection, "state", ""))),
                        "window": self.current_window(),
                        "entities": len(entities),
                        "inventory_slots": len(snapshot["inventory"]),
                        "hotbar_slots": len(snapshot["hotbar"]),
                        "container_slots": len(snapshot["container"]),
                        "function": function_state["name"] if function_state["running"] else "",
                    }

            def selected_slot(self):
                with lock:
                    return client.selected_hotbar_slot

            def selected_item(self):
                with lock:
                    if hasattr(client, "get_selected_item"):
                        return inventory_slot_to_dict(client.get_selected_item())
                    slot = int(client.selected_hotbar_slot)
                    for item in build_inventory_snapshot()["hotbar"]:
                        if int(item.get("slot", -1)) in (slot, slot + 36):
                            return item
                    return None

            def hotbar_slot(self, slot):
                with lock:
                    if hasattr(client, "get_hotbar_slot"):
                        return inventory_slot_to_dict(client.get_hotbar_slot(int(slot)))
                    for item in build_inventory_snapshot()["hotbar"]:
                        if int(item.get("slot", -1)) in (int(slot), int(slot) + 36):
                            return item
                    return None

            def offhand_item(self):
                with lock:
                    if hasattr(client, "get_offhand"):
                        return inventory_slot_to_dict(client.get_offhand())
                    return slot_entry(45, container["slots"].get(45))

            def inventory(self):
                with lock:
                    snapshot = build_inventory_snapshot()
                    return {
                        "window_id": -1 if container["window_id"] is None else int(container["window_id"]),
                        "window_type": -1 if container["type"] is None else int(container["type"]),
                        "state_id": int(container["state_id"]),
                        "hotbar": list(snapshot["hotbar"]),
                        "inventory": list(snapshot["inventory"]),
                        "container": list(snapshot["container"]),
                    }

            def hotbar(self):
                return self.inventory()["hotbar"]

            def main_inventory(self):
                return self.inventory()["inventory"]

            def container(self):
                return self.inventory()["container"]

            def current_window(self):
                with lock:
                    return {
                        "window_id": -1 if container["window_id"] is None else int(container["window_id"]),
                        "window_type": -1 if container["type"] is None else int(container["type"]),
                        "state_id": int(container["state_id"]),
                        "slots": len(container["slots"]),
                    }

            def entities(self):
                with lock:
                    return {int(entity_id): tuple(pos) for entity_id, pos in entities.items()}

            def nearest_entity(self, max_range=64.0):
                with lock:
                    target = nearest_entity(float(max_range))
                    if target is None:
                        return None
                    entity_id, pos, distance = target
                    return {"entity_id": int(entity_id), "position": tuple(pos), "distance": float(distance)}

            def query_entities(self, center=None, radius=64.0, limit=None, sort=True, name=None, entity_type=None, uuid=None, min_radius=0.0):
                with lock:
                    return query_entities_raw(center=center, radius=radius, limit=limit, sort=sort, name=name, entity_type=entity_type, uuid=uuid, min_radius=min_radius)

            def find_entities(self, name=None, entity_type=None, radius=64.0, limit=None, center=None):
                return self.query_entities(center=center, radius=radius, limit=limit, name=name, entity_type=entity_type)

            def nearest_matching_entity(self, name=None, entity_type=None, radius=64.0, center=None):
                matches = self.query_entities(center=center, radius=radius, limit=1, name=name, entity_type=entity_type)
                return matches[0] if matches else None

            def aim(self, max_range=5.0):
                with lock:
                    return ray_aim(float(max_range))

            def movement(self):
                with lock:
                    return {
                        "target": follow_target["target"],
                        "follow_entity": follow_entity_target["entity_id"],
                        "fly_target": fly_target["target"],
                        "path_len": len(path_cache["path"]),
                        "next_waypoint": path_cache["path"][0] if path_cache["path"] else None,
                        "on_ground": bool(physics["on_ground"]),
                        "blocked_ticks": int(physics["blocked_ticks"]),
                        "no_progress_ticks": int(physics["no_progress_ticks"]),
                        "allow_fly": bool(physics["allow_fly"]),
                        "walk_speed": float(movement_settings["walk_speed"]),
                        "fly_speed": float(movement_settings["fly_speed"]),
                    }

            def set_speed(self, speed=None, walk=None, fly=None):
                with lock:
                    return set_movement_speed(speed=speed, walk=walk, fly=fly)

            def speed(self):
                with lock:
                    return dict(movement_settings)

            def block_name(self, x, y, z):
                with lock:
                    return block_name(int(x), int(y), int(z))

            def block(self, x, y, z):
                with lock:
                    info = client.get_block_info(int(x), int(y), int(z))
                    if info is None:
                        return None
                    return {
                        "x": int(x),
                        "y": int(y),
                        "z": int(z),
                        "name": getattr(info, "name", str(info)),
                        "id": getattr(info, "id", None),
                        "state_id": getattr(info, "state_id", None),
                    }

            def find_blocks(self, block, radius=8):
                with lock:
                    if not hasattr(client, "find_blocks"):
                        return []
                    return [tuple(pos) for pos in client.find_blocks(block, radius=int(radius))]

            def nearby_blocks(self, radius=4):
                with lock:
                    if not hasattr(client, "get_nearby_blocks"):
                        return []
                    return [
                        {"position": tuple(pos), "state_id": int(state_id)}
                        for pos, state_id in client.get_nearby_blocks(radius=int(radius))
                    ]

            def query_blocks(self, name=None, center=None, radius=8, limit=256, sort=True, passable=None, solid=None, min_radius=0.0):
                with lock:
                    return query_blocks_raw(name=name, center=center, radius=radius, limit=limit, sort=sort, passable=passable, solid=solid, min_radius=min_radius)

            def find_blocks_query(self, name=None, radius=8, limit=256, center=None, passable=None, solid=None):
                return self.query_blocks(name=name, center=center, radius=radius, limit=limit, passable=passable, solid=solid)

            def nearest_block(self, name=None, radius=8, center=None, passable=None, solid=None):
                matches = self.query_blocks(name=name, center=center, radius=radius, limit=1, passable=passable, solid=solid)
                return matches[0] if matches else None

            def is_chunk_loaded(self, chunk_x, chunk_z=None):
                with lock:
                    if not hasattr(client, "is_chunk_loaded"):
                        return False
                    if chunk_z is None:
                        raise ValueError("chunk_z is required")
                    return client.is_chunk_loaded(int(chunk_x), int(chunk_z))

            def chat(self, message):
                with lock:
                    client.chat(str(message))

            def command(self, command):
                text = str(command)
                with lock:
                    client.command(text[1:] if text.startswith("/") else text)

            def look_at(self, x, y, z):
                with lock:
                    look_at(float(x), float(y), float(z))

            def move_to(self, x, y, z, on_ground=True):
                with lock:
                    return safe_move_to(float(x), float(y), float(z), on_ground=bool(on_ground))

            def follow_to(self, x, y, z, stop=3.0):
                with lock:
                    follow_to(float(x), float(y), float(z), float(stop))

            def goto(self, x, y, z, stop=0.45):
                with lock:
                    follow_to(float(x), float(y), float(z), float(stop))

            def fly_to(self, x, y, z):
                with lock:
                    fly_target["target"] = (float(x), float(y), float(z))

            def allow_fly(self, enabled=True):
                with lock:
                    physics["allow_fly"] = bool(enabled)
                    if not physics["allow_fly"]:
                        fly_target["target"] = None
                    physics["vy"] = 0.0

            def set_physics(self, enabled=True):
                with lock:
                    physics["enabled"] = bool(enabled)
                    if physics["enabled"]:
                        physics["vy"] = 0.0

            def debug(self, enabled=True):
                with lock:
                    debug["enabled"] = bool(enabled)
                    debug["last"] = 0.0

            def show_logs(self, enabled=True):
                emit("function_task", action="show_logs", enabled=bool(enabled))

            def collect(self, radius=8.0):
                emit("function_task", action="collect", radius=float(radius))

            def anti_afk(self, enabled=True):
                emit("function_task", action="antiafk", enabled=bool(enabled))

            def transfer(self):
                emit("function_task", action="transfer")

            def clear_task(self):
                with lock:
                    clear_movement(True)
                emit("function_task", action="clear_task")

            def stop(self):
                with lock:
                    clear_movement(True)

            def slot(self, slot):
                with lock:
                    client.select_hotbar_slot(int(slot))

            def use(self):
                with lock:
                    client.use_item()

            def use_once(self):
                with lock:
                    if hasattr(client, "use_item_once"):
                        client.use_item_once()
                    else:
                        client.use_item()

            def throw_item(self):
                with lock:
                    if hasattr(client, "throw_held_item"):
                        client.throw_held_item()
                    else:
                        client.use_item()

            def start_use(self):
                with lock:
                    if hasattr(client, "start_using_item"):
                        client.start_using_item()
                    else:
                        client.use_item()

            def use_for(self, seconds=1.0, release=True):
                duration = max(0.0, float(seconds))
                with lock:
                    if hasattr(client, "start_using_item"):
                        client.start_using_item()
                    else:
                        client.use_item()
                time.sleep(duration)
                if release:
                    with lock:
                        client.release_use_item()

            def hold_use(self, seconds=1.0):
                self.use_for(seconds, release=False)

            def charge_item(self, ticks=20):
                duration = max(0, int(ticks)) / 20.0
                with lock:
                    if hasattr(client, "start_using_item"):
                        client.start_using_item()
                    else:
                        client.use_item()
                time.sleep(duration)
                with lock:
                    client.release_use_item()

            def use_block(self, x, y, z, face=1):
                with lock:
                    client.use_block(int(x), int(y), int(z), face=int(face))

            def use_held_item_on_block(self, x, y, z, face=1):
                with lock:
                    if hasattr(client, "use_held_item_on_block"):
                        client.use_held_item_on_block(int(x), int(y), int(z), face=int(face))
                    else:
                        client.use_block(int(x), int(y), int(z), face=int(face))

            def dig_start(self, x, y, z, face=1):
                with lock:
                    client.start_digging(int(x), int(y), int(z), face=int(face))

            def dig_stop(self, x, y, z, face=1):
                with lock:
                    client.stop_digging(int(x), int(y), int(z), face=int(face))

            def dig_abort(self, x, y, z, face=1):
                with lock:
                    client.abort_digging(int(x), int(y), int(z), face=int(face))

            def attack_nearest(self, range=5.0):
                with lock:
                    attack_nearest(float(range))

            def attack_entity(self, entity_id):
                with lock:
                    target = entities.get(int(entity_id))
                    if target is not None:
                        look_at(target[0], target[1] + 1.0, target[2])
                    client.attack(int(entity_id))

            def interact_entity(self, entity_id):
                with lock:
                    target = entities.get(int(entity_id))
                    if target is not None:
                        look_at(target[0], target[1] + 1.0, target[2])
                    client.interact_entity(int(entity_id))

            def drop(self):
                with lock:
                    client.drop_stack()

            def drop_one(self):
                with lock:
                    client.drop_item()

            def release_use(self):
                with lock:
                    client.release_use_item()

            def offhand(self):
                with lock:
                    client.swap_offhand()

            def respawn(self):
                with lock:
                    client.respawn()

            def swing(self):
                with lock:
                    client.swing()

            def click_container(self, slot, button=0, mode=0):
                with lock:
                    click_container_slot(int(slot), int(button), int(mode))

            def get_item_from_container(self, slot):
                with lock:
                    click_container_slot(int(slot), 0, 1)

            def quick_move(self, slot):
                with lock:
                    if hasattr(client, "quick_move_slot"):
                        client.quick_move_slot(int(slot), window_id=0 if container["window_id"] is None else int(container["window_id"]))
                    else:
                        click_container_slot(int(slot), 0, 1)

            def move_slot(self, source_slot, target_slot):
                with lock:
                    window_id = 0 if container["window_id"] is None else int(container["window_id"])
                    if hasattr(client, "move_slot"):
                        client.move_slot(int(source_slot), int(target_slot), window_id=window_id)
                    else:
                        click_container_slot(int(source_slot), 0, 0)
                        click_container_slot(int(target_slot), 0, 0)

            def swap_with_hotbar(self, slot, hotbar_slot):
                with lock:
                    window_id = 0 if container["window_id"] is None else int(container["window_id"])
                    if hasattr(client, "swap_with_hotbar"):
                        client.swap_with_hotbar(int(slot), int(hotbar_slot), window_id=window_id)
                    else:
                        click_container_slot(int(slot), int(hotbar_slot), 2)

            def drop_window_slot(self, slot, entire_stack=False):
                with lock:
                    window_id = 0 if container["window_id"] is None else int(container["window_id"])
                    if hasattr(client, "drop_window_slot"):
                        client.drop_window_slot(int(slot), window_id=window_id, entire_stack=bool(entire_stack))
                    else:
                        click_container_slot(int(slot), 1 if entire_stack else 0, 4)

            def close_container(self):
                with lock:
                    close_current_container()

            def request_inventory(self):
                with lock:
                    emit_inventory()

            def sleep(self, seconds):
                deadline = time.time() + max(0.0, float(seconds))
                while time.time() < deadline and self.is_running():
                    time.sleep(min(0.05, deadline - time.time()))

            def log(self, message):
                emit("function_log", message=str(message))

            def is_running(self):
                return running and function_state["running"] and not function_state["stop"]

        """, """
        def resolve_function_spec(spec):
            value = str(spec or "").strip()
            if not value:
                raise ValueError("function spec is empty")
            path_part, function_name = value, "main"
            if ":" in value:
                path_part, function_name = value.rsplit(":", 1)
                function_name = function_name.strip() or "main"
            path_part = os.path.expanduser(path_part.strip())
            if not path_part.endswith(".py"):
                path_part += ".py"
            if os.path.isabs(path_part):
                path = os.path.abspath(path_part)
            else:
                os.makedirs(functions_root, exist_ok=True)
                path = os.path.abspath(os.path.join(functions_root, path_part))
                if os.path.commonpath([functions_root, path]) != functions_root:
                    raise ValueError("relative function path must stay inside config/mcclient/functions")
            if not path.endswith(".py"):
                raise ValueError("function file must be a .py file")
            if not os.path.isfile(path):
                raise FileNotFoundError(path)
            return path, function_name

        def load_function(path, function_name):
            module_name = f"mcclient_bot_function_{abs(hash((path, time.time())))}"
            spec = importlib.util.spec_from_file_location(module_name, path)
            if spec is None or spec.loader is None:
                raise RuntimeError(f"could not load module spec for {path}")
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
                function = getattr(module, function_name, None)
                if not callable(function):
                    raise AttributeError(f"function {function_name!r} not found in {path}")
                finish = getattr(module, "finish", None)
                return function, finish if callable(finish) else None
            finally:
                sys.modules.pop(module_name, None)

        def call_function_finish(api, reason):
            finish = function_state.get("finish")
            if finish is None or function_state.get("finish_called"):
                return
            function_state["finish_called"] = True
            try:
                finish(api)
                emit("function_log", message=f"finish hook completed ({reason})")
            except Exception as exc:
                emit("function_error", path="", function="finish",
                     type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc()[:4000])

        def stop_bot_function(force=False):
            if not function_state["running"]:
                emit("function_log", message="没有正在运行的 Python 函数")
                return
            function_state["stop"] = True
            clear_movement()
            api = BotFunctionApi()
            if force:
                call_function_finish(api, "force_stop")
                thread_id = function_state.get("thread_id")
                if thread_id is not None:
                    try:
                        result = ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(int(thread_id)), ctypes.py_object(SystemExit))
                        if result > 1:
                            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(int(thread_id)), None)
                            emit("function_error", path="", function=function_state["name"],
                                 type="RuntimeError", message="强制停止命中了多个线程，已回滚", traceback="")
                    except Exception as exc:
                        emit("function_error", path="", function=function_state["name"],
                             type=type(exc).__name__, message=f"强制停止失败: {exc}", traceback="")
                emit("function_force_stopped", function=function_state["name"])
            else:
                emit("function_stop_requested", function=function_state["name"])

        def run_function_worker(path, function_name, args):
            emit("function_started", path=path, function=function_name, args=args)
            api = BotFunctionApi()
            try:
                function, finish = load_function(path, function_name)
                with lock:
                    function_state["finish"] = finish
                    function_state["thread_id"] = threading.get_ident()
                result = function(api, *args)
                emit("function_finished", path=path, function=function_name, result="" if result is None else str(result)[:800])
            except SystemExit:
                emit("function_finished", path=path, function=function_name, result="force stopped")
            except Exception as exc:
                emit("function_error", path=path, function=function_name,
                     type=type(exc).__name__, message=str(exc), traceback=traceback.format_exc()[:4000])
            finally:
                with lock:
                    call_function_finish(api, "stop" if function_state["stop"] else "finish")
                    function_state["running"] = False
                    function_state["stop"] = False
                    function_state["name"] = ""
                    function_state["finish"] = None
                    function_state["finish_called"] = False
                    function_state["thread_id"] = None

        def start_bot_function(spec, args_text):
            if function_state["running"]:
                emit("function_error", path="", function=function_state["name"],
                     type="RuntimeError", message="已有 Python 函数正在运行")
                return
            try:
                path, function_name = resolve_function_spec(spec)
                args = shlex.split(args_text or "")
            except Exception as exc:
                emit("function_error", path=str(spec or ""), function="",
                     type=type(exc).__name__, message=str(exc), traceback="")
                return
            function_state["running"] = True
            function_state["stop"] = False
            function_state["name"] = f"{path}:{function_name}"
            function_state["finish"] = None
            function_state["finish_called"] = False
            function_state["thread_id"] = None
            thread = threading.Thread(target=run_function_worker, args=(path, function_name, args), daemon=True)
            thread.start()

        def nearest_entity(max_range):
            pos = client.position
            if pos is None:
                return None
            px, py, pz = pos
            best = None
            best_dist = max_range * max_range
            for entity_id, epos in list(entities.items()):
                dx = epos[0] - px
                dy = epos[1] - py
                dz = epos[2] - pz
                dist = dx * dx + dy * dy + dz * dz
                if 0.64 < dist <= best_dist:
                    best = (entity_id, epos, math.sqrt(dist))
                    best_dist = dist
            return best

        def attack_nearest(max_range):
            target = nearest_entity(max_range)
            if target is None:
                emit("message", message="附近没有可攻击实体")
                return
            entity_id, epos, distance = target
            look_at(epos[0], epos[1] + 1.0, epos[2])
            client.attack(entity_id)
            emit("message", message=f"已瞄准并攻击实体 {entity_id} 距离 {distance:.1f}")

        def safe_move_to(x, y, z, on_ground=True):
            pos = movement_origin()
            if pos is None:
                debug_follow("移动被拦截/等待服务器位置", 0.0, 0, None, 0.0, 0.0, 0.0)
                return False
            px, py, pz = pos
            dx, dy, dz = x - px, y - py, z - pz
            horizontal = math.sqrt(dx * dx + dz * dz)
            if horizontal > MAX_MOVE_HORIZONTAL or abs(dy) > MAX_MOVE_VERTICAL:
                debug_follow("移动被拦截/单步过大", math.sqrt(dx * dx + dy * dy + dz * dz), 0, None, dx, dy, dz)
                return False
            client.move_to(x, y, z, on_ground=on_ground)
            return True

        def safe_move_and_look(x, y, z, yaw, pitch, on_ground=True):
            pos = movement_origin()
            if pos is None:
                debug_follow("移动被拦截/等待服务器位置", 0.0, 0, None, 0.0, 0.0, 0.0)
                return False
            px, py, pz = pos
            dx, dy, dz = x - px, y - py, z - pz
            horizontal = math.sqrt(dx * dx + dz * dz)
            if horizontal > MAX_MOVE_HORIZONTAL or abs(dy) > MAX_MOVE_VERTICAL:
                debug_follow("移动被拦截/单步过大", math.sqrt(dx * dx + dy * dy + dz * dz), 0, None, dx, dy, dz)
                return False
            client.move_and_look(x, y, z, yaw, pitch, on_ground=on_ground)
            return True

        def confirm_server_position(packet):
            if type(packet).__name__ != "PlayPosition" or movement_origin() is None:
                return
            now = time.time()
            px, py, pz = movement_origin()
            previous = sync_state["last_pos"]
            sync_state["last_pos"] = (px, py, pz)
            sync_state["awaiting_play_position"] = False
            moved = 0.0
            if previous is not None:
                moved = math.sqrt((px - previous[0]) ** 2 + (py - previous[1]) ** 2 + (pz - previous[2]) ** 2)
            sync_state["pause_until"] = now + 0.25
            ground_y = physics_ground_y(px, py, pz)
            grounded = ground_y is not None and abs(py - float(ground_y)) <= 0.08
            if ground_y is None and abs(py - round(py)) <= 0.08 and physics.get("on_ground", True):
                grounded = True
            #region agent log
            cursor_debug_log("H4,H5", "BotPythonBridge.py:confirm_server_position", "server position confirmed", {
                "client_position": client.position,
                "server_position": getattr(client, "server_position", None),
                "previous_position": previous,
                "moved": moved,
                "ground_y": ground_y,
                "grounded": grounded,
                "awaiting_play_position": sync_state.get("awaiting_play_position"),
                "pause_until_ms": int(max(0.0, sync_state.get("pause_until", now) - now) * 1000),
            })
            #endregion
            physics["vy"] = 0.0
            physics["on_ground"] = grounded
            physics["blocked_ticks"] = 0
            physics["no_progress_ticks"] = 0
            physics["progress_key"] = None
            physics["progress_distance"] = None
            physics["progress_time"] = 0.0
            path_cache["path"] = []
            if debug["enabled"]:
                if moved > 0.01 or now - sync_state["last_message"] > 2.0:
                    sync_state["last_message"] = now
                    emit("message", message=f"服务器位置校正 {px:.2f} {py:.2f} {pz:.2f}")

        def block_name(x, y, z):
            info = client.get_block_info(x, y, z)
            if info is None:
                return None
            return info.name

        def normalize_block_name(name):
            if name is None:
                return None
            return name.split(":", 1)[1] if ":" in name else name

        def is_passable_name(name):
            name = normalize_block_name(name)
            if name is None:
                return False
            passable_exact = {
                "air", "cave_air", "void_air", "water", "seagrass", "tall_seagrass",
                "kelp", "kelp_plant", "short_grass", "tall_grass", "fern",
                "large_fern", "dead_bush", "sweet_berry_bush", "crimson_roots",
                "warped_roots", "nether_sprouts", "vine", "weeping_vines",
                "twisting_vines", "cobweb", "tripwire", "rail", "grass"
            }
            if name in passable_exact:
                return True
            passable_suffixes = (
                "_torch", "_button", "_lever", "_sign", "_wall_sign", "_hanging_sign",
                "_wall_hanging_sign", "_banner", "_wall_banner", "_rail", "_carpet",
                "_flower", "_sapling", "_mushroom", "_pressure_plate", "_coral",
                "_coral_fan", "_coral_wall_fan"
            )
            return name.endswith(passable_suffixes)

        def is_passable(x, y, z):
            return is_passable_name(block_name(x, y, z))

        def is_solid_floor(x, y, z):
            name = normalize_block_name(block_name(x, y, z))
            if name is None:
                return False
            if is_passable_name(name):
                return False
            unsafe_exact = {"lava", "fire", "soul_fire", "cactus", "powder_snow"}
            if name in unsafe_exact:
                return False
            return "campfire" not in name

        def stand_y(x, y, z):
            candidates = [y, y + 1, y - 1, y + 2, y - 2, y - 3, y - 4, y - 5]
            for yy in candidates:
                if is_solid_floor(x, yy - 1, z) and is_passable(x, yy, z) and is_passable(x, yy + 1, z):
                    return yy
            return None

        def can_stand_at(x, y, z):
            return is_solid_floor(x, y - 1, z) and is_passable(x, y, z) and is_passable(x, y + 1, z)

        def movement_clear(from_x, from_y, from_z, to_x, to_y, to_z):
            if not can_stand_at(to_x, to_y, to_z):
                return False
            if to_y > from_y:
                if to_y - from_y > 1:
                    return False
                # A jump needs both the current head space and the destination head space clear.
                if not is_passable(from_x, from_y + 2, from_z):
                    return False
            if to_y < from_y - 4:
                return False
            return True

        def body_clear_at(x, y, z):
            return is_passable(math.floor(x), math.floor(y), math.floor(z)) and is_passable(math.floor(x), math.floor(y) + 1, math.floor(z))

        def physics_clear_at(x, y, z):
            # Approximate the player's 0.6-wide collision box using center and four side probes.
            for ox, oz in ((0.0, 0.0), (0.31, 0.0), (-0.31, 0.0), (0.0, 0.31), (0.0, -0.31)):
                if not body_clear_at(x + ox, y, z + oz):
                    return False
            return True

        def movement_segment_clear(from_x, from_y, from_z, to_x, to_y, to_z):
            if not physics_clear_at(to_x, to_y, to_z):
                return False
            distance = math.sqrt((to_x - from_x) ** 2 + (to_y - from_y) ** 2 + (to_z - from_z) ** 2)
            if distance <= 0.24:
                return True
            steps = max(1, math.ceil(distance / 0.08))
            for i in range(1, steps + 1):
                t = i / steps
                x = from_x + (to_x - from_x) * t
                y = from_y + (to_y - from_y) * t
                z = from_z + (to_z - from_z) * t
                if not body_clear_at(x, y, z):
                    return False
            return True

        def physics_ground_y(x, y, z):
            best = None
            for yy in range(math.floor(y), math.floor(y) - 9, -1):
                sy = stand_y(math.floor(x), yy, math.floor(z))
                if sy is not None and float(sy) <= y + 0.08:
                    if best is None or sy > best:
                        best = sy
            return best

        def physics_reset_path(reason, distance, path_len, waypoint, dx, dy, dz):
            pos = movement_origin()
            block_context = {}
            try:
                if pos is not None:
                    px, py, pz = pos
                    block_context["feet"] = block_name(math.floor(px), math.floor(py), math.floor(pz))
                    block_context["head"] = block_name(math.floor(px), math.floor(py + 1.0), math.floor(pz))
                    block_context["below"] = block_name(math.floor(px), math.floor(py - 1.0), math.floor(pz))
                if waypoint is not None:
                    block_context["waypoint_feet"] = block_name(int(waypoint[0]), int(waypoint[1]), int(waypoint[2]))
                    block_context["waypoint_head"] = block_name(int(waypoint[0]), int(waypoint[1]) + 1, int(waypoint[2]))
            except Exception as exc:
                block_context["error"] = type(exc).__name__
            #region agent log
            agent_debug_log("H20,H21", "BotPythonBridge.py:physics_reset_path", "movement path reset with context", {
                "reason": reason,
                "pos": pos,
                "distance": distance,
                "path_len": path_len,
                "waypoint": waypoint,
                "delta": [dx, dy, dz],
                "blocked_ticks": physics["blocked_ticks"],
                "no_progress_ticks": physics["no_progress_ticks"],
                "progress_key": physics["progress_key"],
                "progress_distance": physics["progress_distance"],
                "block_context": block_context,
            })
            #endregion
            physics["vy"] = 0.0
            physics["on_ground"] = False
            physics["blocked_ticks"] = 0
            physics["no_progress_ticks"] = 0
            physics["progress_key"] = None
            physics["progress_distance"] = None
            physics["progress_time"] = 0.0
            path_cache["path"] = []
            path_cache["target"] = None
            debug_follow(reason, distance, path_len, waypoint, dx, dy, dz)
            emit("message", message=reason)

        """, """
        def physics_step_to(tx, ty, tz, waypoint, distance, path_len, dx, dy, dz):
            pos = movement_origin()
            if pos is None:
                return False
            px, py, pz = pos
            horizontal = max(0.001, math.sqrt(dx * dx + dz * dz))
            target_yaw = math.degrees(math.atan2(dz, dx)) - 90.0
            yaw_error = abs(wrap_degrees(target_yaw - client.rotation[0]))
            yaw = approach_angle(client.rotation[0], target_yaw, MAX_TURN_DEGREES_PER_TICK)
            ground_y = physics_ground_y(px, py, pz)
            grounded = ground_y is not None and abs(py - float(ground_y)) <= 0.08
            physics["on_ground"] = grounded
            if grounded and physics["vy"] < 0.0:
                py = float(ground_y)
                physics["vy"] = 0.0

            wants_jump = ty > py + 0.15
            if wants_jump and grounded:
                wx = waypoint[0] if waypoint is not None else math.floor(tx)
                wz = waypoint[2] if waypoint is not None else math.floor(tz)
                step_y = math.floor(py)
                can_jump = (
                    is_solid_floor(wx, step_y, wz)
                    and is_passable(wx, step_y + 1, wz)
                    and is_passable(wx, step_y + 2, wz)
                    and is_passable(math.floor(px), step_y + 2, math.floor(pz))
                )
                if can_jump and horizontal < 1.35:
                    physics["vy"] = 0.42
                    physics["on_ground"] = False
                    grounded = False

            if not grounded:
                next_y = py + physics["vy"]
                physics["vy"] = (physics["vy"] - 0.08) * 0.98
            else:
                next_y = py

            landing_y = physics_ground_y(px, next_y, pz)
            if landing_y is not None and next_y <= float(landing_y):
                next_y = float(landing_y)
                physics["vy"] = 0.0
                physics["on_ground"] = True
                grounded = True

            walk_step = float(movement_settings["walk_speed"])
            step = walk_step if grounded else walk_step * 0.75
            if grounded and yaw_error > 45.0:
                step *= 0.65
            if grounded and yaw_error > 110.0:
                step *= 0.35
            next_x = px + dx / horizontal * min(step, horizontal)
            next_z = pz + dz / horizontal * min(step, horizontal)

            # Once airborne, rise before pushing into the higher block. While still grounded,
            # keep approaching the jump point so a too-distant waypoint does not freeze movement.
            if wants_jump and not grounded and next_y < ty + 0.08:
                next_x = px
                next_z = pz

            moved_horizontally = (next_x - px) * (next_x - px) + (next_z - pz) * (next_z - pz)
            if not movement_segment_clear(px, py, pz, next_x, next_y, next_z):
                if not grounded and physics_clear_at(px, next_y, pz):
                    next_x = px
                    next_z = pz
                    moved_horizontally = 0.0
                    if abs(next_y - py) > 0.02:
                        physics["no_progress_ticks"] = 0
                    else:
                        physics["no_progress_ticks"] += 1
                    if physics["no_progress_ticks"] >= 8:
                        physics_reset_path("跳跃水平受阻/重新规划", distance, path_len, waypoint, dx, dy, dz)
                        return False
                else:
                    physics["blocked_ticks"] += 1
                    if physics["blocked_ticks"] >= 3:
                        physics_reset_path("物理碰撞/重新规划", distance, path_len, waypoint, dx, dy, dz)
                    return False
            else:
                physics["blocked_ticks"] = 0
                vertical_progress = abs(next_y - py) > 0.02 or (wants_jump and not grounded)
                if horizontal > 0.35 and moved_horizontally < 0.0025 and yaw_error <= 110.0 and not vertical_progress:
                    physics["no_progress_ticks"] += 1
                    if physics["no_progress_ticks"] >= 10:
                        physics_reset_path("移动无进展/重新规划", distance, path_len, waypoint, dx, dy, dz)
                        return False
                else:
                    physics["no_progress_ticks"] = 0

            sent = safe_move_and_look(next_x, next_y, next_z, yaw, client.rotation[1], on_ground=physics["on_ground"])
            if sent:
                state_name = "物理转向" if grounded and yaw_error > 45.0 else ("物理跳跃" if wants_jump and not grounded else ("物理下落" if not physics["on_ground"] else "物理移动"))
                detail = f"vy={physics['vy']:.2f} ground={physics['on_ground']} yaw_err={yaw_error:.1f}"
                debug_follow(state_name, distance, path_len, waypoint, dx, dy, dz, detail)
            elif time.time() - agent_debug["last_physics"] >= 0.5:
                agent_debug["last_physics"] = time.time()
                #region agent log
                agent_debug_log("H3,H4", "BotPythonBridge.py:physics_step_to", "physics_step_to did not send movement packet", {
                    "pos": [px, py, pz],
                    "next": [next_x, next_y, next_z],
                    "target": [tx, ty, tz],
                    "distance": distance,
                    "path_len": path_len,
                    "waypoint": waypoint,
                    "grounded": grounded,
                    "yaw_error": yaw_error,
                    "blocked_ticks": physics["blocked_ticks"],
                    "no_progress_ticks": physics["no_progress_ticks"],
                })
                #endregion
            return sent

        def physics_idle_step():
            pos = movement_origin()
            if pos is None:
                return
            px, py, pz = pos
            ground_y = physics_ground_y(px, py, pz)
            grounded = ground_y is not None and abs(py - float(ground_y)) <= 0.08
            if grounded:
                if abs(py - float(ground_y)) > 0.001:
                    safe_move_and_look(px, float(ground_y), pz, client.rotation[0], client.rotation[1], on_ground=True)
                physics["vy"] = 0.0
                physics["on_ground"] = True
                return
            if ground_y is None and physics.get("on_ground", True) and abs(py - round(py)) <= 0.08:
                physics["vy"] = 0.0
                return
            if physics["on_ground"] and physics["vy"] >= 0.0:
                physics["vy"] = -0.08
            next_y = py + physics["vy"]
            physics["vy"] = (physics["vy"] - 0.08) * 0.98
            landing_y = physics_ground_y(px, next_y, pz)
            if landing_y is not None and next_y <= float(landing_y):
                next_y = float(landing_y)
                physics["vy"] = 0.0
                physics["on_ground"] = True
            else:
                physics["on_ground"] = False
            safe_move_and_look(px, next_y, pz, client.rotation[0], client.rotation[1], on_ground=physics["on_ground"])

        def physics_idle_tick(reason):
            if physics.get("enabled", True):
                physics_idle_step()
            elif time.time() - agent_debug["last_physics"] >= 1.0:
                agent_debug["last_physics"] = time.time()
                #region agent log
                agent_debug_log("H31", "BotPythonBridge.py:physics_idle_tick", "physics idle skipped because engine is disabled", {
                    "reason": reason,
                    "position": client.position,
                    "on_ground": physics["on_ground"],
                    "vy": physics["vy"],
                    "allow_fly": physics["allow_fly"],
                })
                #endregion

        def fly_step():
            if not physics["allow_fly"] or fly_target["target"] is None:
                return
            pos = movement_origin()
            if pos is None:
                return
            px, py, pz = pos
            tx, ty, tz = fly_target["target"]
            dx, dy, dz = tx - px, ty - py, tz - pz
            distance = math.sqrt(dx * dx + dy * dy + dz * dz)
            if distance <= 0.35:
                fly_target["target"] = None
                physics["vy"] = 0.0
                emit("message", message="fly已到达目标")
                return
            step = min(float(movement_settings["fly_speed"]), distance)
            nx = px + dx / distance * step
            ny = py + dy / distance * step
            nz = pz + dz / distance * step
            yaw = math.degrees(math.atan2(dz, dx)) - 90.0
            safe_move_and_look(nx, ny, nz, yaw, client.rotation[1], on_ground=False)

        def nearest_stand_y(x, y, z, radius=3):
            best = None
            best_dist = 1.0e9
            for r in range(radius + 1):
                for ox in range(-r, r + 1):
                    for oz in range(-r, r + 1):
                        if max(abs(ox), abs(oz)) != r:
                            continue
                        sy = stand_y(x + ox, y, z + oz)
                        if sy is None:
                            continue
                        dist = ox * ox + oz * oz + abs(sy - y) * 0.5
                        if dist < best_dist:
                            best_dist = dist
                            best = (x + ox, sy, z + oz)
                if best is not None:
                    return best
            return None

        def astar_path(start, goal, goal_tolerance=0, max_nodes=1800):
            sx, sy, sz = start
            gx, gy, gz = goal
            requested_start = start
            requested_goal = goal
            sy = stand_y(sx, sy, sz)
            resolved_goal = nearest_stand_y(gx, gy, gz)
            if sy is None or resolved_goal is None:
                #region agent log
                agent_debug_log("H3a,H3b", "BotPythonBridge.py:astar_path", "astar_path failed to resolve stand positions", {
                    "requested_start": requested_start,
                    "requested_goal": requested_goal,
                    "resolved_start_y": sy,
                    "resolved_goal": resolved_goal,
                })
                #endregion
                return []
            start = (sx, sy, sz)
            goal = resolved_goal
            gx, gy, gz = goal
            if start == goal and requested_start != requested_goal:
                #region agent log
                agent_debug_log("H32,H33", "BotPythonBridge.py:astar_path", "astar_path resolved goal to current stand position", {
                    "requested_start": requested_start,
                    "requested_goal": requested_goal,
                    "resolved_start": start,
                    "resolved_goal": goal,
                    "goal_tolerance": goal_tolerance,
                    "start_blocks": {
                        "feet": block_name(start[0], start[1], start[2]),
                        "head": block_name(start[0], start[1] + 1, start[2]),
                        "below": block_name(start[0], start[1] - 1, start[2]),
                    },
                    "requested_goal_blocks": {
                        "feet": block_name(requested_goal[0], requested_goal[1], requested_goal[2]),
                        "head": block_name(requested_goal[0], requested_goal[1] + 1, requested_goal[2]),
                        "below": block_name(requested_goal[0], requested_goal[1] - 1, requested_goal[2]),
                    },
                })
                #endregion

            def heuristic(node):
                return abs(node[0] - gx) + abs(node[1] - gy) * 1.5 + abs(node[2] - gz)

            open_set = [(heuristic(start), 0.0, start)]
            came_from = {}
            cost = {start: 0.0}
            visited = 0
            best = start
            best_h = heuristic(start)
            reached_goal = False
            goal_outside_local_window = abs(gx - sx) > 48 or abs(gz - sz) > 48

            while open_set and visited < max_nodes:
                _, cur_cost, cur = heapq.heappop(open_set)
                if cur_cost != cost.get(cur):
                    continue
                visited += 1
                h = heuristic(cur)
                if h < best_h:
                    best = cur
                    best_h = h
                if h <= goal_tolerance:
                    best = cur
                    reached_goal = True
                    break
                cx, cy, cz = cur
                for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                    nx, nz = cx + dx, cz + dz
                    if abs(nx - sx) > 48 or abs(nz - sz) > 48:
                        continue
                    for ny in (cy, cy + 1, cy - 1, cy - 2, cy - 3, cy - 4):
                        if dx != 0 and dz != 0 and (not can_stand_at(cx + dx, ny, cz) or not can_stand_at(cx, ny, cz + dz)):
                            continue
                        if not movement_clear(cx, cy, cz, nx, ny, nz):
                            continue
                        step = 1.42 if dx != 0 and dz != 0 else 1.0
                        vertical_cost = max(0, ny - cy) * 1.2 + max(0, cy - ny) * 0.25
                        next_node = (nx, ny, nz)
                        next_cost = cur_cost + step + vertical_cost
                        if next_cost >= cost.get(next_node, 1.0e9):
                            continue
                        cost[next_node] = next_cost
                        came_from[next_node] = cur
                        heapq.heappush(open_set, (next_cost + heuristic(next_node), next_cost, next_node))

            if not reached_goal and not goal_outside_local_window:
                #region agent log
                agent_debug_log("H3c,H3d", "BotPythonBridge.py:astar_path", "astar_path exhausted local search without reaching goal", {
                    "requested_start": requested_start,
                    "requested_goal": requested_goal,
                    "resolved_start": start,
                    "resolved_goal": goal,
                    "visited": visited,
                    "max_nodes": max_nodes,
                    "best": best,
                    "best_h": best_h,
                    "goal_tolerance": goal_tolerance,
                    "open_set_remaining": len(open_set),
                })
                #endregion
                return []

            path = []
            cur = best
            while cur != start:
                path.append(cur)
                cur = came_from.get(cur)
                if cur is None:
                    #region agent log
                    agent_debug_log("H32,H33", "BotPythonBridge.py:astar_path", "astar_path reconstruction failed", {
                        "requested_start": requested_start,
                        "requested_goal": requested_goal,
                        "resolved_start": start,
                        "resolved_goal": goal,
                        "best": best,
                        "visited": visited,
                    })
                    #endregion
                    return []
            path.reverse()
            return path

        def local_recovery_waypoint(px, py, pz, tx, ty, tz):
            sx, sy, sz = math.floor(px), math.floor(py), math.floor(pz)
            best = None
            best_score = 1.0e9
            current_dist = abs(sx - math.floor(tx)) + abs(sy - math.floor(ty)) * 1.2 + abs(sz - math.floor(tz))
            for dx in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx == 0 and dz == 0:
                        continue
                    nx, nz = sx + dx, sz + dz
                    if dx != 0 and dz != 0:
                        # Do not squeeze diagonally through corners; try cardinal moves first on rough terrain.
                        if not any(can_stand_at(sx + dx, yy, sz) for yy in (sy, sy + 1, sy - 1, sy - 2, sy - 3)):
                            continue
                        if not any(can_stand_at(sx, yy, sz + dz) for yy in (sy, sy + 1, sy - 1, sy - 2, sy - 3)):
                            continue
                    for ny in (sy, sy + 1, sy - 1, sy - 2, sy - 3, sy - 4):
                        if not movement_clear(sx, sy, sz, nx, ny, nz):
                            continue
                        score = abs(nx - math.floor(tx)) + abs(ny - math.floor(ty)) * 1.2 + abs(nz - math.floor(tz))
                        if score > current_dist + 1.0:
                            continue
                        if score < best_score:
                            best_score = score
                            best = (nx, ny, nz)
            return best

        """, """
        def follow_step(tx, ty, tz, stop_distance):
            now_for_pause = time.time()
            if now_for_pause < sync_state["pause_until"]:
                #region agent log
                agent_debug_log("H4", "BotPythonBridge.py:follow_step", "follow_step paused by server position sync", {
                    "pause_remaining_ms": int((sync_state["pause_until"] - now_for_pause) * 1000),
                    "target": [tx, ty, tz],
                    "stop": stop_distance,
                    "pos": client.position,
                })
                #endregion
                return
            pos = movement_origin()
            if pos is None:
                debug_follow("等待位置", 0.0, 0, None, 0.0, 0.0, 0.0)
                #region agent log
                agent_debug_log("H4", "BotPythonBridge.py:follow_step", "follow_step has no client position", {
                    "target": [tx, ty, tz],
                    "stop": stop_distance,
                })
                #endregion
                return
            px, py, pz = pos
            dx, dy, dz = tx - px, ty - py, tz - pz
            distance = math.sqrt(dx * dx + dy * dy + dz * dz)
            if now_for_pause - agent_debug["last_follow"] >= 1.0:
                agent_debug["last_follow"] = now_for_pause
                #region agent log
                agent_debug_log("H3,H4", "BotPythonBridge.py:follow_step", "follow_step planning movement", {
                    "pos": [px, py, pz],
                    "target": [tx, ty, tz],
                    "stop": stop_distance,
                    "distance": distance,
                    "path_target": path_cache["target"],
                    "path_len": len(path_cache["path"]),
                    "sync_pause_until": sync_state["pause_until"],
                })
                #endregion
            if distance > MAX_SAFE_FOLLOW_DISTANCE or abs(dy) > MAX_SAFE_VERTICAL_DELTA:
                path_cache["path"] = []
                debug_follow("目标过远/等待同步", distance, 0, None, dx, dy, dz)
                #region agent log
                agent_debug_log("H3", "BotPythonBridge.py:follow_step", "follow_step rejected unsafe target distance", {
                    "distance": distance,
                    "dy": dy,
                    "target": [tx, ty, tz],
                    "pos": [px, py, pz],
                })
                #endregion
                return
            ground_y = physics_ground_y(px, py, pz)
            airborne_without_path = (
                not path_cache["path"]
                and not physics.get("on_ground", True)
                and (ground_y is None or abs(py - float(ground_y)) > 0.35)
                and physics["vy"] <= 0.0
            )
            if airborne_without_path:
                #region agent log
                agent_debug_log("H24", "BotPythonBridge.py:follow_step", "follow_step waiting to land before replanning", {
                    "pos": [px, py, pz],
                    "target": [tx, ty, tz],
                    "ground_y": ground_y,
                    "vy": physics["vy"],
                    "distance": distance,
                    "path_target": path_cache["target"],
                    "path_len": len(path_cache["path"]),
                })
                #endregion
                physics_idle_tick("airborne_without_path")
                debug_follow("空中等待落地", distance, 0, None, dx, dy, dz)
                return
            if distance <= stop_distance:
                path_cache["path"] = []
                follow_target["target"] = None
                debug_follow("到达停止距离", distance, 0, None, dx, dy, dz)
                return
            start = (math.floor(px), math.floor(py), math.floor(pz))
            goal = (math.floor(tx), math.floor(ty), math.floor(tz))
            now = time.time()
            cached_target = path_cache["target"]
            if cached_target != goal or now - path_cache["time"] > 1.0 or not path_cache["path"]:
                path_cache["target"] = goal
                path_cache["time"] = now
                goal_tolerance = 2 if stop_distance >= 2.0 else 0
                path_cache["path"] = astar_path(start, goal, goal_tolerance)
            path = path_cache["path"]
            mode = "astar"
            waypoint = None
            current_floor_x = math.floor(px)
            current_floor_y = math.floor(py) - 1
            current_floor_z = math.floor(pz)
            current_floor_name = block_name(current_floor_x, current_floor_y, current_floor_z)
            current_floor_solid = is_solid_floor(current_floor_x, current_floor_y, current_floor_z)
            if path:
                while path:
                    wx, wy, wz = path[0]
                    horizontal_sq = (px - (wx + 0.5)) ** 2 + (pz - (wz + 0.5)) ** 2
                    lower_waypoint = float(wy) < py - 0.45
                    if horizontal_sq < 0.18 and (abs(py - float(wy)) < 0.45 or (lower_waypoint and current_floor_solid)):
                        path.pop(0)
                    else:
                        break
            if path:
                wx, wy, wz = path[0]
                waypoint = (wx, wy, wz)
                tx, ty, tz = wx + 0.5, float(wy), wz + 0.5
                sx, sy, sz = math.floor(px), math.floor(py), math.floor(pz)
                if abs(wx - sx) == 1 and abs(wz - sz) == 1 and physics["on_ground"]:
                    center_x, center_z = sx + 0.5, sz + 0.5
                    center_offset_sq = (px - center_x) ** 2 + (pz - center_z) ** 2
                    center_dx = center_x - px
                    center_dz = center_z - pz
                    center_moves_toward_waypoint = center_dx * dx + center_dz * dz > 0.0
                    if center_offset_sq > 0.04 and center_moves_toward_waypoint and movement_segment_clear(px, py, pz, center_x, py, center_z):
                        waypoint = (sx, sy, sz)
                        tx, ty, tz = center_x, py, center_z
                dx, dy, dz = tx - px, ty - py, tz - pz
                distance = max(0.001, math.sqrt(dx * dx + dy * dy + dz * dz))
            else:
                path_cache["target"] = None
                if start == goal:
                    waypoint = goal
                else:
                    recovery = local_recovery_waypoint(px, py, pz, tx, ty, tz)
                    if recovery is None:
                        debug_follow("A*无路径/等待重新规划", distance, 0, None, dx, dy, dz)
                        #region agent log
                        agent_debug_log("H3", "BotPythonBridge.py:follow_step", "follow_step found no astar or recovery path", {
                            "start": start,
                            "goal": goal,
                            "distance": distance,
                            "target": [tx, ty, tz],
                            "pos": [px, py, pz],
                        })
                        #endregion
                        return
                    wx, wy, wz = recovery
                    waypoint = recovery
                    tx, ty, tz = wx + 0.5, float(wy), wz + 0.5
                dx, dy, dz = tx - px, ty - py, tz - pz
                distance = max(0.001, math.sqrt(dx * dx + dy * dy + dz * dz))
                debug_follow("精确目标微调" if start == goal else "局部地形恢复", distance, 0, waypoint, dx, dy, dz)
            if abs(dx) > 1.8 or abs(dz) > 1.8 or abs(dy) > 1.2:
                path_cache["path"] = []
                debug_follow("waypoint异常/重新规划", distance, 0, waypoint, dx, dy, dz)
                return
            progress_key = waypoint if waypoint is not None else goal
            if physics["progress_key"] != progress_key:
                physics["progress_key"] = progress_key
                physics["progress_distance"] = distance
                physics["progress_time"] = now
            elif physics["progress_distance"] is None or distance < physics["progress_distance"] - 0.04:
                physics["progress_distance"] = distance
                physics["progress_time"] = now
            target_yaw = math.degrees(math.atan2(dz, dx)) - 90.0
            if abs(wrap_degrees(target_yaw - client.rotation[0])) > 60.0:
                physics["progress_time"] = now
            elif now - physics["progress_time"] > 1.8:
                physics_reset_path("移动卡住/重新规划", distance, len(path), waypoint, dx, dy, dz)
                return
            physics_step_to(tx, ty, tz, waypoint, distance, len(path), dx, dy, dz)

        def debug_follow(reason, distance, path_len, waypoint, dx, dy, dz, detail=""):
            if not debug["enabled"]:
                return
            now = time.time()
            if now - debug["last"] < 1.0:
                return
            debug["last"] = now
            wp_text = "none" if waypoint is None else f"{waypoint[0]},{waypoint[1]},{waypoint[2]}"
            emit(
                "message",
                message=(
                    f"debug move {reason} dist={distance:.2f} "
                    f"path={path_len} wp={wp_text} d=({dx:.2f},{dy:.2f},{dz:.2f})"
                    + (f" {detail}" if detail else "")
                ),
            )

        def clear_movement(disable_cpvp=False):
            if disable_cpvp:
                cpvp_state["enabled"] = False
                cpvp_state["target_id"] = None
                cpvp_state["anchor_state"] = 0
                cpvp_state["anchor_pos"] = None
                cpvp_state["anchor_shield"] = None
                cpvp_state["anchor_wait"] = 0
                cpvp_state["pve_chase"] = {}
                cpvp_state["temporarily_rejected_targets"] = {}
                cpvp_state["last_reject_counts"] = {}
                cpvp_state["last_reject_samples"] = {}
            follow_target["target"] = None
            follow_entity_target["entity_id"] = None
            follow_entity_target["missing_since"] = 0.0
            fly_target["target"] = None
            path_cache["target"] = None
            path_cache["path"] = []
            physics["blocked_ticks"] = 0
            physics["no_progress_ticks"] = 0
            physics["progress_key"] = None
            physics["progress_distance"] = None
            physics["progress_time"] = 0.0

        def follow_to(tx, ty, tz, stop_distance):
            previous = follow_target["target"]
            cpvp_state["enabled"] = False
            cpvp_state["target_id"] = None
            fly_target["target"] = None
            follow_entity_target["entity_id"] = None
            follow_entity_target["missing_since"] = 0.0
            target_changed = previous is None or math.sqrt((previous[0] - tx) ** 2 + (previous[1] - ty) ** 2 + (previous[2] - tz) ** 2) > 1.0
            if target_changed:
                path_cache["target"] = None
                path_cache["path"] = []
                physics["blocked_ticks"] = 0
                physics["no_progress_ticks"] = 0
                physics["progress_key"] = None
                physics["progress_distance"] = None
                physics["progress_time"] = 0.0
            follow_target["target"] = (tx, ty, tz)
            follow_target["stop"] = stop_distance
            #region agent log
            agent_debug_log("H2,H5", "BotPythonBridge.py:follow_to", "follow_to target assigned", {
                "previous": previous,
                "target": [tx, ty, tz],
                "stop": stop_distance,
                "target_changed": target_changed,
                "cpvp_enabled": cpvp_state["enabled"],
                "fly_target": fly_target["target"],
                "position": client.position,
            })
            #endregion

        def follow_entity(entity_id, stop_distance):
            cpvp_state["enabled"] = False
            cpvp_state["target_id"] = None
            fly_target["target"] = None
            follow_target["target"] = None
            if follow_entity_target["entity_id"] != entity_id:
                path_cache["target"] = None
                path_cache["path"] = []
                physics["blocked_ticks"] = 0
                physics["no_progress_ticks"] = 0
                physics["progress_key"] = None
                physics["progress_distance"] = None
                physics["progress_time"] = 0.0
            follow_entity_target["entity_id"] = entity_id
            follow_entity_target["stop"] = stop_distance
            follow_entity_target["missing_since"] = 0.0

        def stop_follow():
            clear_movement(True)

        """, """
        def movement_loop():
            while running:
                try:
                    with lock:
                        target = follow_target["target"]
                        stop_distance = follow_target["stop"]
                        entity_id = follow_entity_target["entity_id"]
                        now = time.time()
                        if now - agent_debug["last_movement"] >= 1.0:
                            agent_debug["last_movement"] = now
                            #region agent log
                            agent_debug_log("H2,H4,H5", "BotPythonBridge.py:movement_loop", "movement_loop dispatch state", {
                                "cpvp_enabled": cpvp_state["enabled"],
                                "cpvp_mode": cpvp_state.get("mode"),
                                "follow_target": target,
                                "follow_stop": stop_distance,
                                "follow_entity": entity_id,
                                "fly_target": fly_target["target"],
                                "position": client.position,
                                "rotation": client.rotation,
                                "running": running,
                            })
                            #endregion
                        if cpvp_state["enabled"]:
                            cpvp_step()
                        elif entity_id is not None:
                            epos = entities.get(entity_id)
                            if epos is None:
                                if follow_entity_target.get("missing_since", 0.0) <= 0.0:
                                    follow_entity_target["missing_since"] = now
                                missing_for = now - float(follow_entity_target.get("missing_since", now))
                                if missing_for > FOLLOW_ENTITY_MISSING_SECONDS:
                                    reset_navigation_state(clear_follow=True, reason="follow_entity_missing_timeout", entity_id=entity_id)
                                    physics_idle_tick("follow_entity_missing_timeout")
                                else:
                                    debug_follow("等待实体位置", 0.0, 0, None, 0.0, 0.0, 0.0)
                                    physics_idle_tick("waiting_entity_position")
                            else:
                                follow_entity_target["missing_since"] = 0.0
                                follow_step(epos[0], epos[1], epos[2], follow_entity_target["stop"])
                        elif target is not None:
                            follow_step(target[0], target[1], target[2], stop_distance)
                        elif fly_target["target"] is not None:
                            fly_step()
                        else:
                            physics_idle_tick("idle")
                except Exception as exc:
                    emit("error", message=str(exc), type=type(exc).__name__)
                time.sleep(0.05)

        def poll_loop():
            global running
            while running:
                try:
                    packet = client.poll()
                    with lock:
                        confirm_server_position(packet)
                        update_entity(packet)
                        update_container(packet)
                    emit("state", **state())
                except TimeoutError:
                    continue
                except Exception as exc:
                    emit("error", message=str(exc), type=type(exc).__name__)
                    running = False
                    break

        register_window_events()

        try:
            client.connect(username)
            emit("ready", **state())
            threading.Thread(target=poll_loop, daemon=True).start()
            threading.Thread(target=movement_loop, daemon=True).start()
            for line in sys.stdin:
                if not line.strip():
                    continue
                try:
                    cmd = json.loads(line)
                    action = cmd.get("action")
                    #region agent log
                    agent_debug_log("H1,H2,H5", "BotPythonBridge.py:stdin_command", "command received by python bridge", {
                        "action": action,
                        "cmd_keys": sorted(list(cmd.keys())),
                        "position": client.position,
                        "follow_target_before": follow_target["target"],
                        "follow_entity_before": follow_entity_target["entity_id"],
                        "fly_target_before": fly_target["target"],
                        "cpvp_enabled_before": cpvp_state["enabled"],
                    })
                    #endregion
                    with lock:
                        if action == "close":
                            running = False
                            client.close()
                            emit("closed")
                            break
                        elif action == "chat":
                            text = cmd.get("message", "")
                            if text.startswith("/"):
                                client.command(text[1:])
                            else:
                                client.chat(text)
                        elif action == "move":
                            clear_movement(True)
                            pos = movement_origin() or (0.0, 0.0, 0.0)
                            yaw, pitch = client.rotation
                            forward = float(cmd.get("forward", 0.0))
                            strafe = float(cmd.get("strafe", 0.0))
                            jump = bool(cmd.get("jump", False))
                            speed = float(cmd.get("speed", 0.25))
                            rad = math.radians(yaw)
                            dx = -math.sin(rad) * forward * speed + math.cos(rad) * strafe * speed
                            dz = math.cos(rad) * forward * speed + math.sin(rad) * strafe * speed
                            dy = 0.42 if jump else 0.0
                            safe_move_to(pos[0] + dx, pos[1] + dy, pos[2] + dz, on_ground=not jump)
                        elif action == "move_to":
                            clear_movement(True)
                            safe_move_to(float(cmd["x"]), float(cmd["y"]), float(cmd["z"]), on_ground=bool(cmd.get("on_ground", True)))
                        elif action == "follow_to":
                            follow_to(float(cmd["x"]), float(cmd["y"]), float(cmd["z"]), float(cmd.get("stop", 3.0)))
                        elif action == "follow_entity":
                            follow_entity(int(cmd["entity_id"]), float(cmd.get("stop", 3.0)))
                        elif action == "stop_follow":
                            stop_follow()
                        elif action == "clear_movement":
                            clear_movement(True)
                        elif action == "allow_fly":
                            physics["allow_fly"] = bool(cmd.get("enabled", False))
                            if not physics["allow_fly"]:
                                fly_target["target"] = None
                            physics["vy"] = 0.0
                            emit("message", message="allowfly " + ("on" if physics["allow_fly"] else "off"))
                        elif action == "set_physics":
                            physics["enabled"] = bool(cmd.get("enabled", True))
                            if physics["enabled"]:
                                physics["vy"] = 0.0
                            emit("message", message="physics " + ("on" if physics["enabled"] else "off"))
                        elif action == "set_speed":
                            speeds = set_movement_speed(cmd.get("speed"), cmd.get("walk"), cmd.get("fly"))
                            emit("message", message=f"speed walk={speeds['walk_speed']:.2f} fly={speeds['fly_speed']:.2f}")
                        elif action == "fly_to":
                            cpvp_state["enabled"] = False
                            cpvp_state["target_id"] = None
                            if not physics["allow_fly"]:
                                emit("message", message="fly需要先 /bot allowfly <name> on")
                            else:
                                follow_target["target"] = None
                                follow_entity_target["entity_id"] = None
                                follow_entity_target["missing_since"] = 0.0
                                path_cache["path"] = []
                                path_cache["target"] = None
                                fly_target["target"] = (float(cmd["x"]), float(cmd["y"]), float(cmd["z"]))
                                emit("message", message="fly目标已设置")
                        elif action == "debug":
                            debug["enabled"] = bool(cmd.get("enabled", False))
                            debug["last"] = 0.0
                            emit("message", message="move debug " + ("on" if debug["enabled"] else "off"))
                        elif action == "request_inventory":
                            emit_inventory()
                        elif action == "run_function":
                            start_bot_function(cmd.get("function", ""), cmd.get("args", ""))
                        elif action == "stop_function":
                            stop_bot_function(False)
                        elif action == "force_stop_function":
                            stop_bot_function(True)
                        elif action == "start_cpvp":
                            start_cpvp(cmd.get("ignore", ""), mode=cmd.get("mode", "cpvp"), aggressive=cpvp_parse_bool(cmd.get("aggressive", False)))
                        elif action == "start_pve":
                            start_cpvp(cmd.get("ignore", ""), mode="pve")
                        elif action == "stop_cpvp":
                            stop_cpvp()
                        elif action == "look":
                            yaw, pitch = client.rotation
                            client.look(yaw + float(cmd.get("yaw", 0.0)), max(-90.0, min(90.0, pitch + float(cmd.get("pitch", 0.0)))))
                        elif action == "look_at":
                            look_at(float(cmd["x"]), float(cmd["y"]), float(cmd["z"]))
                        elif action == "slot":
                            client.select_hotbar_slot(int(cmd.get("slot", 0)))
                        elif action == "drop":
                            client.drop_stack()
                        elif action == "drop_one":
                            client.drop_item()
                        elif action == "use":
                            client.use_item()
                        elif action == "use_block":
                            client.use_block(int(cmd["x"]), int(cmd["y"]), int(cmd["z"]), face=int(cmd.get("face", 1)))
                        elif action == "special_block":
                            x, y, z = int(cmd["x"]), int(cmd["y"]), int(cmd["z"])
                            look_at(x + 0.5, y + 0.5, z + 0.5)
                            client.use_block(x, y, z, face=int(cmd.get("face", 1)))
                            client.swing()
                            emit("message", message=f"已使用特殊方块 {x} {y} {z}")
                        elif action == "getitem_container":
                            click_container_slot(int(cmd.get("slot", 0)))
                        elif action == "click_container":
                            click_container_slot(
                                int(cmd.get("slot", 0)),
                                int(cmd.get("button", 0)),
                                int(cmd.get("mode", 0))
                            )
                        elif action == "close_container":
                            close_current_container()
                        elif action == "interact":
                            entity_id = int(cmd["entity_id"])
                            pos = entities.get(entity_id)
                            if pos is not None:
                                look_at(pos[0], pos[1] + 1.0, pos[2])
                            client.interact_entity(entity_id)
                        elif action == "dig_start":
                            client.start_digging(int(cmd["x"]), int(cmd["y"]), int(cmd["z"]), face=int(cmd.get("face", 1)))
                        elif action == "dig_stop":
                            client.stop_digging(int(cmd["x"]), int(cmd["y"]), int(cmd["z"]), face=int(cmd.get("face", 1)))
                        elif action == "dig_abort":
                            client.abort_digging(int(cmd["x"]), int(cmd["y"]), int(cmd["z"]), face=int(cmd.get("face", 1)))
                        elif action == "release_use":
                            client.release_use_item()
                        elif action == "offhand":
                            client.swap_offhand()
                        elif action == "swing":
                            client.swing()
                        elif action == "attack_nearest":
                            attack_nearest(float(cmd.get("range", 5.0)))
                        elif action == "attack_entity":
                            entity_id = int(cmd["entity_id"])
                            pos = entities.get(entity_id)
                            if pos is not None:
                                look_at(pos[0], pos[1] + 1.0, pos[2])
                            client.attack(entity_id)
                        elif action == "respawn":
                            client.respawn()
                        #region agent log
                        agent_debug_log("H1,H2,H5", "BotPythonBridge.py:stdin_command", "command handled by python bridge", {
                            "action": action,
                            "position": client.position,
                            "follow_target_after": follow_target["target"],
                            "follow_entity_after": follow_entity_target["entity_id"],
                            "fly_target_after": fly_target["target"],
                            "cpvp_enabled_after": cpvp_state["enabled"],
                            "path_target_after": path_cache["target"],
                            "path_len_after": len(path_cache["path"]),
                        })
                        #endregion
                        emit("state", **state())
                except Exception as exc:
                    #region agent log
                    agent_debug_log("H1", "BotPythonBridge.py:stdin_command", "command handling raised exception", {
                        "line": line.strip()[:300],
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                        "traceback": traceback.format_exc(),
                    })
                    #endregion
                    emit("error", message=str(exc), type=type(exc).__name__)
        except Exception as exc:
            emit("error", message=str(exc), type=type(exc).__name__, traceback=traceback.format_exc())
        finally:
            try:
                client.close()
            except Exception:
                pass
        """);

    private final BotProfile profile;
    private Process process;
    private BufferedWriter writer;
    private final BlockingQueue<String> outboundCommands = new LinkedBlockingQueue<>(MAX_PENDING_COMMANDS);
    private Thread writerThread;
    private volatile boolean acceptingCommands;
    private String lastPlainLine = "";

    public BotPythonBridge(BotProfile profile) {
        this.profile = profile;
    }

    public boolean start(String host, int port) {
        try {
            ProcessBuilder builder = new ProcessBuilder(
                "python3", "-u", "-c", SCRIPT, host, String.valueOf(port), profile.name(), System.getProperty("user.dir"));
            findPymcclientSourcePath().ifPresent(path -> {
                String existing = builder.environment().get("PYTHONPATH");
                builder.environment().put("PYTHONPATH", existing == null || existing.isBlank()
                    ? path.toString()
                    : path + System.getProperty("path.separator") + existing);
            });
            builder.redirectErrorStream(true);
            outboundCommands.clear();
            process = builder.start();
            writer = new BufferedWriter(new OutputStreamWriter(process.getOutputStream(), StandardCharsets.UTF_8));
            acceptingCommands = true;
            writerThread = new Thread(this::writeLoop, "mcclient-pymcclient-writer-" + profile.name());
            writerThread.setDaemon(true);
            writerThread.start();
            Thread reader = new Thread(this::readLoop, "mcclient-pymcclient-" + profile.name());
            reader.setDaemon(true);
            reader.start();
            profile.announce("已启动 pymcclient 子进程");
            return true;
        } catch (IOException ex) {
            profile.announce("启动 pymcclient 失败: " + ex.getMessage());
            return false;
        }
    }

    private java.util.Optional<Path> findPymcclientSourcePath() {
        Path start = Path.of(System.getProperty("user.dir")).toAbsolutePath();
        for (Path current = start; current != null; current = current.getParent()) {
            Path candidate = current.resolve("pymcclient").resolve("src");
            if (Files.isDirectory(candidate.resolve("pymcclient"))) {
                return java.util.Optional.of(candidate);
            }
        }
        Path homeCandidate = Path.of(System.getProperty("user.home"), "mccl", "pymcclient", "src");
        if (Files.isDirectory(homeCandidate.resolve("pymcclient"))) {
            return java.util.Optional.of(homeCandidate);
        }
        return java.util.Optional.empty();
    }

    public void stop() {
        send("{\"action\":\"close\"}");
        acceptingCommands = false;
        outboundCommands.offer(STOP_WRITER);
        if (process != null) {
            process.destroy();
        }
    }

    public void chat(String message) {
        send("{\"action\":\"chat\",\"message\":\"" + escape(message) + "\"}");
    }

    public void move(double forward, double strafe, boolean jump, double speed) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"move\",\"forward\":%.4f,\"strafe\":%.4f,\"jump\":%s,\"speed\":%.4f}",
            forward, strafe, jump, speed));
    }

    public void moveTo(double x, double y, double z) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"move_to\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f}", x, y, z));
    }

    public void followTo(double x, double y, double z, double stopDistance) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"follow_to\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f,\"stop\":%.3f}",
            x, y, z, stopDistance));
    }

    public void followEntity(int entityId, double stopDistance) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"follow_entity\",\"entity_id\":%d,\"stop\":%.3f}", entityId, stopDistance));
    }

    public void stopFollow() {
        send("{\"action\":\"stop_follow\"}");
    }

    public void clearMovement() {
        send("{\"action\":\"clear_movement\"}");
    }

    public void setDebug(boolean enabled) {
        send("{\"action\":\"debug\",\"enabled\":" + enabled + "}");
    }

    public void requestInventory() {
        send("{\"action\":\"request_inventory\"}");
    }

    public void runFunction(String functionSpec, String args) {
        send("{\"action\":\"run_function\",\"function\":\"" + escape(functionSpec) + "\",\"args\":\"" + escape(args) + "\"}");
    }

    public void stopFunction(boolean force) {
        send(force ? "{\"action\":\"force_stop_function\"}" : "{\"action\":\"stop_function\"}");
    }

    public void startCpvp(String ignoreList) {
        startCpvp(ignoreList, false);
    }

    public void startCpvp(String ignoreList, boolean aggressive) {
        send("{\"action\":\"start_cpvp\",\"mode\":\"cpvp\",\"aggressive\":" + aggressive
            + ",\"ignore\":\"" + escape(ignoreList == null ? "" : ignoreList) + "\"}");
    }

    public void startPve(String ignoreList) {
        send("{\"action\":\"start_pve\",\"ignore\":\"" + escape(ignoreList == null ? "" : ignoreList) + "\"}");
    }

    public void stopCpvp() {
        send("{\"action\":\"stop_cpvp\"}");
    }

    public void allowFly(boolean enabled) {
        send("{\"action\":\"allow_fly\",\"enabled\":" + enabled + "}");
    }

    public void setPhysics(boolean enabled) {
        send("{\"action\":\"set_physics\",\"enabled\":" + enabled + "}");
    }

    public void setSpeed(double speed) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"set_speed\",\"speed\":%.4f}", speed));
    }

    public void flyTo(double x, double y, double z) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"fly_to\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f}", x, y, z));
    }

    public void look(float yaw, float pitch) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"look\",\"yaw\":%.3f,\"pitch\":%.3f}", yaw, pitch));
    }

    public void lookAt(double x, double y, double z) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"look_at\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f}", x, y, z));
    }

    public void slot(int slot) {
        send("{\"action\":\"slot\",\"slot\":" + slot + "}");
    }

    public void drop() {
        send("{\"action\":\"drop\"}");
    }

    public void dropOne() {
        send("{\"action\":\"drop_one\"}");
    }

    public void use() {
        send("{\"action\":\"use\"}");
    }

    public void useBlock(int x, int y, int z, int face) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"use_block\",\"x\":%d,\"y\":%d,\"z\":%d,\"face\":%d}", x, y, z, face));
    }

    public void specialBlock(int x, int y, int z, int face) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"special_block\",\"x\":%d,\"y\":%d,\"z\":%d,\"face\":%d}", x, y, z, face));
    }

    public void getItemFromContainer(int slot) {
        send("{\"action\":\"getitem_container\",\"slot\":" + slot + "}");
    }

    public void clickContainer(int slot, int button, int mode) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"click_container\",\"slot\":%d,\"button\":%d,\"mode\":%d}", slot, button, mode));
    }

    public void closeContainer() {
        send("{\"action\":\"close_container\"}");
    }

    public void swing() {
        send("{\"action\":\"swing\"}");
    }

    public void attackNearest(double range) {
        send(String.format(Locale.ROOT, "{\"action\":\"attack_nearest\",\"range\":%.3f}", range));
    }

    public void attackEntity(int entityId) {
        send("{\"action\":\"attack_entity\",\"entity_id\":" + entityId + "}");
    }

    public void interactEntity(int entityId) {
        send("{\"action\":\"interact\",\"entity_id\":" + entityId + "}");
    }

    public void dig(String action, int x, int y, int z, int face) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"dig_%s\",\"x\":%d,\"y\":%d,\"z\":%d,\"face\":%d}",
            escape(action), x, y, z, face));
    }

    public void releaseUse() {
        send("{\"action\":\"release_use\"}");
    }

    public void swapOffhand() {
        send("{\"action\":\"offhand\"}");
    }

    public void respawn() {
        send("{\"action\":\"respawn\"}");
    }

    private void send(String json) {
        if (writer == null || !acceptingCommands) return;
        if (!outboundCommands.offer(json)) {
            profile.setLastMessage("pymcclient 命令队列已满，已丢弃一条命令");
        }
    }

    private void writeLoop() {
        try {
            while (true) {
                String json = outboundCommands.take();
                if (STOP_WRITER.equals(json)) {
                    break;
                }
                writer.write(json);
                writer.newLine();
                writer.flush();
            }
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
        } catch (IOException ex) {
            profile.announce("pymcclient 发送命令失败: " + ex.getMessage());
        } finally {
            acceptingCommands = false;
        }
    }

    private void readLoop() {
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                handleLine(line);
            }
        } catch (IOException ex) {
            profile.announce("pymcclient 输出读取失败: " + ex.getMessage());
        } finally {
            acceptingCommands = false;
            outboundCommands.offer(STOP_WRITER);
            if (profile.isOnline()) {
                profile.setState(BotProfile.State.OFFLINE);
                profile.announce("pymcclient 已退出");
            }
        }
    }

    private void handleLine(String line) {
        if (!line.startsWith("{")) {
            String trimmed = line.trim();
            if (trimmed.isEmpty() || trimmed.equals("pymcclient") || trimmed.equals(lastPlainLine)) {
                return;
            }
            lastPlainLine = trimmed;
            profile.announce("pymcclient: " + line);
            return;
        }
        String event = extractString(line, "event");
        if ("ready".equals(event) || "state".equals(event)) {
            profile.setState(BotProfile.State.ONLINE);
            profile.setPosition(extractDouble(line, "x", profile.x()), extractDouble(line, "y", profile.y()), extractDouble(line, "z", profile.z()));
            profile.setRotation((float) extractDouble(line, "yaw", profile.yaw()), (float) extractDouble(line, "pitch", profile.pitch()));
            profile.setHealth((float) extractDouble(line, "health", profile.health()));
            profile.setSelectedSlot((int) extractDouble(line, "slot", profile.selectedSlot()));
            if ("ready".equals(event)) {
                profile.announce("pymcclient 已进入游戏");
            }
        } else if ("error".equals(event)) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("pymcclient 错误: " + extractString(line, "type") + " " + extractString(line, "message"));
        } else if ("closed".equals(event)) {
            profile.setState(BotProfile.State.OFFLINE);
            profile.announce("pymcclient 已关闭");
        } else if ("message".equals(event)) {
            profile.announce(extractString(line, "message"));
        } else if ("transfer".equals(event)) {
            profile.setState(BotProfile.State.CONNECTING);
            profile.announce("服务器请求转服 -> " + extractString(line, "host") + ":" + (int) extractDouble(line, "port", 25565));
        } else if ("server_switch".equals(event)) {
            profile.setState(BotProfile.State.CONNECTING);
            profile.setPosition(0.0, 0.0, 0.0);
            profile.announce("服务器在同一Play连接内切换世界/服务器，等待新位置包");
        } else if ("bot_log".equals(event) && profile.showLogs()) {
            String source = extractString(line, "source");
            String text = extractString(line, "text");
            profile.announce("§8[" + source + "] §f" + text);
        } else if ("function_started".equals(event)) {
            profile.announce("Python函数开始: " + extractString(line, "path") + ":" + extractString(line, "function"));
        } else if ("function_stop_requested".equals(event)) {
            profile.announce("已请求停止Python函数: " + extractString(line, "function"));
        } else if ("function_force_stopped".equals(event)) {
            profile.announce("已强制停止Python函数: " + extractString(line, "function"));
        } else if ("function_finished".equals(event)) {
            String result = extractString(line, "result");
            profile.announce(result.isBlank()
                ? "Python函数完成: " + extractString(line, "function")
                : "Python函数完成: " + extractString(line, "function") + " -> " + result);
        } else if ("function_error".equals(event)) {
            String message = extractString(line, "message");
            String type = extractString(line, "type");
            profile.announce("Python函数错误: " + type + (message.isBlank() ? "" : " " + message));
        } else if ("function_log".equals(event)) {
            profile.announce("§8[function] §f" + extractString(line, "message"));
        } else if ("function_task".equals(event)) {
            handleFunctionTask(line);
        } else if ("inventory".equals(event)) {
            handleInventory(line);
        }
    }

    private void handleFunctionTask(String line) {
        String action = extractString(line, "action");
        switch (action) {
            case "show_logs" -> {
                boolean enabled = extractBoolean(line, "enabled", false);
                profile.setShowLogs(enabled);
                profile.announce(enabled ? "Python函数已开启日志显示" : "Python函数已关闭日志显示");
            }
            case "collect" -> {
                double radius = extractDouble(line, "radius", 8.0);
                profile.setTask(BotTask.collect(radius));
                profile.announce(String.format(Locale.ROOT, "Python函数开始拾取 %.1f 格内物品", radius));
            }
            case "antiafk" -> {
                boolean enabled = extractBoolean(line, "enabled", true);
                profile.setTask(enabled ? BotTask.antiAfk() : BotTask.idle());
                profile.announce(enabled ? "Python函数开启防AFK" : "Python函数关闭防AFK");
            }
            case "transfer" -> {
                profile.setTask(BotTask.transfer());
                profile.announce("Python函数启动 transfer 任务");
            }
            case "clear_task" -> {
                profile.setTask(BotTask.idle());
                profile.announce("Python函数已清除任务");
            }
            default -> profile.announce("未知Python函数任务: " + action);
        }
    }

    private void handleInventory(String line) {
        try {
            JsonObject json = JsonParser.parseString(line).getAsJsonObject();
            int windowId = getInt(json, "window_id", -1);
            int windowType = getInt(json, "window_type", -1);
            int stateId = getInt(json, "state_id", 0);
            List<BotInventorySlot> hotbar = parseSlots(json.getAsJsonArray("hotbar"));
            List<BotInventorySlot> inventory = parseSlots(json.getAsJsonArray("inventory"));
            List<BotInventorySlot> container = parseSlots(json.getAsJsonArray("container"));
            String rawItems = getString(json, "raw_items", "");
            Map<Integer, String> rawSlots = parseRawSlotUpdates(json.getAsJsonObject("raw_slots"));
            profile.updateInventorySnapshot(
                windowId,
                windowType,
                stateId,
                hotbar,
                inventory,
                container,
                rawItems,
                rawSlots
            );
        } catch (RuntimeException ex) {
            profile.announce("解析背包同步失败: " + ex.getMessage());
        }
    }

    private static Map<Integer, String> parseRawSlotUpdates(JsonObject object) {
        Map<Integer, String> updates = new HashMap<>();
        if (object == null) return updates;
        for (Map.Entry<String, JsonElement> entry : object.entrySet()) {
            try {
                updates.put(Integer.parseInt(entry.getKey()), entry.getValue().getAsString());
            } catch (RuntimeException ignored) {
            }
        }
        return updates;
    }

    private static List<BotInventorySlot> parseSlots(JsonArray array) {
        List<BotInventorySlot> slots = new ArrayList<>();
        if (array == null) return slots;
        for (JsonElement element : array) {
            if (!element.isJsonObject()) continue;
            JsonObject object = element.getAsJsonObject();
            slots.add(new BotInventorySlot(
                getInt(object, "slot", 0),
                getInt(object, "item_id", 0),
                getInt(object, "count", 0),
                getString(object, "label", ""),
                getString(object, "raw", "")
            ));
        }
        return slots;
    }

    private static int getInt(JsonObject object, String key, int fallback) {
        JsonElement element = object.get(key);
        if (element == null || element.isJsonNull()) return fallback;
        try {
            return element.getAsInt();
        } catch (RuntimeException ex) {
            return fallback;
        }
    }

    private static String getString(JsonObject object, String key, String fallback) {
        JsonElement element = object.get(key);
        if (element == null || element.isJsonNull()) return fallback;
        try {
            return element.getAsString();
        } catch (RuntimeException ex) {
            return fallback;
        }
    }

    private static String extractString(String json, String key) {
        String marker = "\"" + key + "\":";
        int start = json.indexOf(marker);
        if (start < 0) return "";
        start = json.indexOf('"', start + marker.length());
        if (start < 0) return "";
        StringBuilder value = new StringBuilder();
        boolean escaped = false;
        for (int i = start + 1; i < json.length(); i++) {
            char c = json.charAt(i);
            if (escaped) {
                value.append(c);
                escaped = false;
            } else if (c == '\\') {
                escaped = true;
            } else if (c == '"') {
                break;
            } else {
                value.append(c);
            }
        }
        return value.toString();
    }

    private static double extractDouble(String json, String key, double fallback) {
        String marker = "\"" + key + "\":";
        int start = json.indexOf(marker);
        if (start < 0) return fallback;
        start += marker.length();
        int end = start;
        while (end < json.length() && "-+.0123456789eE".indexOf(json.charAt(end)) >= 0) {
            end++;
        }
        try {
            return Double.parseDouble(json.substring(start, end));
        } catch (NumberFormatException ex) {
            return fallback;
        }
    }

    private static boolean extractBoolean(String json, String key, boolean fallback) {
        String marker = "\"" + key + "\":";
        int start = json.indexOf(marker);
        if (start < 0) return fallback;
        start += marker.length();
        if (json.startsWith("true", start)) return true;
        if (json.startsWith("false", start)) return false;
        return fallback;
    }

    private static String escape(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "");
    }
}

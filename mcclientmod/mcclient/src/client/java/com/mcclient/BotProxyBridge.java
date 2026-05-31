package com.mcclient;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

public class BotProxyBridge {
    private static final int PROXY_PORT = 25565;

    private static final String SCRIPT = """
        import json, os, sys, threading, traceback
        sys.path.insert(0, os.path.expanduser("~/pymcclient/src"))
        from pymcclient import MinecraftMitmProxy

        remote_host = sys.argv[1]
        remote_port = int(sys.argv[2])
        listen_port = int(sys.argv[3])
        proxy = MinecraftMitmProxy(
            listen_host="127.0.0.1",
            listen_port=listen_port,
            remote_host=remote_host,
            remote_port=remote_port,
        )
        terrain_ready = set()
        MAX_MOVE_HORIZONTAL = 0.36
        MAX_MOVE_VERTICAL = 0.60

        def emit(event, **data):
            data["event"] = event
            print(json.dumps(data, ensure_ascii=False), flush=True)

        proxy.on_event("connected", lambda ctx: emit("message", message=f"proxy客户端已连接 #{ctx.id}"))
        proxy.on_event("play_ready", lambda ctx: emit("message", message=f"proxy进入Play #{ctx.id}，等待地形包"))
        proxy.on_event("closed", lambda ctx: emit("message", message=f"proxy连接已关闭 #{ctx.id}"))
        proxy.on_event("error", lambda ctx: emit("error", message=str(ctx.error), type=type(ctx.error).__name__))

        def proxy_state():
            session = proxy.active_session
            if session is None:
                return {}
            pos = session.position or (0.0, 0.0, 0.0)
            yaw, pitch = session.rotation
            return {"x": pos[0], "y": pos[1], "z": pos[2], "yaw": yaw, "pitch": pitch}

        def safe_proxy_move_to(x, y, z, on_ground=True):
            session = proxy.active_session
            if session is None or session.position is None:
                emit("message", message="proxy移动被拦截/等待服务器位置")
                return False
            import math
            px, py, pz = session.position
            dx, dy, dz = x - px, y - py, z - pz
            horizontal = math.sqrt(dx * dx + dz * dz)
            if horizontal > MAX_MOVE_HORIZONTAL or abs(dy) > MAX_MOVE_VERTICAL:
                emit("message", message=f"proxy移动被拦截/单步过大 d=({dx:.2f},{dy:.2f},{dz:.2f})")
                return False
            proxy.move_to(x, y, z, on_ground=on_ground)
            return True

        def safe_proxy_move_and_look(x, y, z, yaw, pitch, on_ground=True):
            session = proxy.active_session
            if session is None or session.position is None:
                emit("message", message="proxy移动被拦截/等待服务器位置")
                return False
            import math
            px, py, pz = session.position
            dx, dy, dz = x - px, y - py, z - pz
            horizontal = math.sqrt(dx * dx + dz * dz)
            if horizontal > MAX_MOVE_HORIZONTAL or abs(dy) > MAX_MOVE_VERTICAL:
                emit("message", message=f"proxy移动被拦截/单步过大 d=({dx:.2f},{dy:.2f},{dz:.2f})")
                return False
            proxy.move_and_look(x, y, z, yaw, pitch, on_ground=on_ground)
            return True

        def on_packet(ctx):
            if not ctx.last_packets:
                return
            packet = ctx.last_packets[-1]
            if (
                packet.direction.value == "server_to_client"
                and packet.state.value == "play"
                and packet.name in {"map_chunk", "map_chunk_decode_error"}
                and ctx.id not in terrain_ready
            ):
                terrain_ready.add(ctx.id)
                emit("ready")
                emit("message", message=f"proxy地形已加载 #{ctx.id}，可以使用 /bot command")

        proxy.on_event("packet", on_packet)

        def move_step(forward, strafe, jump, speed):
            session = proxy.active_session
            if session is None:
                raise RuntimeError("proxy play session is not ready")
            import math
            pos = session.position or (0.0, 0.0, 0.0)
            yaw, pitch = session.rotation
            rad = math.radians(yaw)
            dx = -math.sin(rad) * forward * speed + math.cos(rad) * strafe * speed
            dz = math.cos(rad) * forward * speed + math.sin(rad) * strafe * speed
            dy = 0.42 if jump else 0.0
            safe_proxy_move_to(pos[0] + dx, pos[1] + dy, pos[2] + dz, on_ground=not jump)

        def move_toward(tx, ty, tz, stop_distance):
            session = proxy.active_session
            if session is None:
                raise RuntimeError("proxy play session is not ready")
            import math
            px, py, pz = session.position or (0.0, 0.0, 0.0)
            dx, dy, dz = tx - px, ty - py, tz - pz
            distance = math.sqrt(dx * dx + dy * dy + dz * dz)
            if distance <= stop_distance:
                return
            speed = min(0.18, distance)
            climbing = dy > 0.15
            nx = px + dx / distance * speed
            ny = py + (0.30 if climbing else max(-0.25, min(0.10, dy)))
            nz = pz + dz / distance * speed
            yaw = math.degrees(math.atan2(dz, dx)) - 90.0
            safe_proxy_move_and_look(nx, ny, nz, yaw, session.rotation[1], on_ground=not climbing)

        try:
            proxy.start()
            host, _reported_port = proxy.local_address
            port = listen_port
            emit("proxy_ready", host=host, port=port)
            for line in sys.stdin:
                if not line.strip():
                    continue
                try:
                    cmd = json.loads(line)
                    action = cmd.get("action")
                    if action == "close":
                        proxy.stop()
                        emit("closed")
                        break
                    if action == "chat":
                        text = cmd.get("message", "")
                        if text.startswith("/"):
                            proxy.command(text[1:])
                        else:
                            proxy.chat(text)
                    elif action == "command":
                        proxy.command(cmd.get("command", "").lstrip("/"))
                    elif action == "respawn":
                        proxy.respawn()
                    elif action == "use":
                        proxy.use_item()
                    elif action == "swing":
                        proxy.swing()
                    elif action == "move":
                        move_step(
                            float(cmd.get("forward", 0.0)),
                            float(cmd.get("strafe", 0.0)),
                            bool(cmd.get("jump", False)),
                            float(cmd.get("speed", 0.25)),
                        )
                    elif action == "move_to":
                        move_toward(float(cmd["x"]), float(cmd["y"]), float(cmd["z"]), float(cmd.get("stop", 0.8)))
                    elif action == "look_at":
                        pos = proxy.active_session.position
                        tx, ty, tz = float(cmd["x"]), float(cmd["y"]), float(cmd["z"])
                        import math
                        dx, dy, dz = tx - pos[0], ty - (pos[1] + 1.62), tz - pos[2]
                        horizontal = max(0.001, math.sqrt(dx * dx + dz * dz))
                        yaw = math.degrees(math.atan2(dz, dx)) - 90.0
                        pitch = max(-90.0, min(90.0, -math.degrees(math.atan2(dy, horizontal))))
                        proxy.look(yaw, pitch)
                    emit("state", **proxy_state())
                except Exception as exc:
                    emit("error", message=str(exc), type=type(exc).__name__)
        except Exception as exc:
            emit("error", message=str(exc), type=type(exc).__name__, traceback=traceback.format_exc())
        finally:
            try:
                proxy.stop()
            except Exception:
                pass
        """;

    private final BotProfile profile;
    private Process process;
    private BufferedWriter writer;
    private BufferedReader reader;
    private String host;
    private int port;

    public BotProxyBridge(BotProfile profile) {
        this.profile = profile;
    }

    public boolean start(String remoteHost, int remotePort) {
        try {
            ProcessBuilder builder = new ProcessBuilder(
                "python3", "-u", "-c", SCRIPT,
                remoteHost, String.valueOf(remotePort), String.valueOf(PROXY_PORT)
            );
            builder.redirectErrorStream(true);
            process = builder.start();
            writer = new BufferedWriter(new OutputStreamWriter(process.getOutputStream(), StandardCharsets.UTF_8));
            reader = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8));

            long deadline = System.currentTimeMillis() + 10000L;
            String line;
            while (System.currentTimeMillis() < deadline && (line = reader.readLine()) != null) {
                if (!line.startsWith("{")) {
                    profile.announce("proxy: " + line);
                    continue;
                }
                String event = extractString(line, "event");
                if ("proxy_ready".equals(event)) {
                    host = extractString(line, "host");
                    port = (int) extractDouble(line, "port", 0);
                    if (port <= 0) {
                        port = PROXY_PORT;
                    }
                    Thread outputReader = new Thread(this::readLoop, "mcclient-proxy-" + profile.name());
                    outputReader.setDaemon(true);
                    outputReader.start();
                    profile.announce("pymcclient proxy 已启动 " + host + ":" + port);
                    return true;
                }
                handleLine(line);
            }
            profile.announce("启动 pymcclient proxy 超时");
            stop();
            return false;
        } catch (IOException ex) {
            profile.announce("启动 pymcclient proxy 失败: " + ex.getMessage());
            stop();
            return false;
        }
    }

    public void stop() {
        send("{\"action\":\"close\"}");
        if (process != null) {
            process.destroy();
        }
    }

    public String host() {
        return host == null || host.isBlank() ? "127.0.0.1" : host;
    }

    public int port() {
        return port;
    }

    public void chat(String message) {
        send("{\"action\":\"chat\",\"message\":\"" + escape(message) + "\"}");
    }

    public void command(String command) {
        send("{\"action\":\"command\",\"command\":\"" + escape(command) + "\"}");
    }

    public void respawn() {
        send("{\"action\":\"respawn\"}");
    }

    public void use() {
        send("{\"action\":\"use\"}");
    }

    public void swing() {
        send("{\"action\":\"swing\"}");
    }

    public void move(double forward, double strafe, boolean jump, double speed) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"move\",\"forward\":%.4f,\"strafe\":%.4f,\"jump\":%s,\"speed\":%.4f}",
            forward, strafe, jump, speed));
    }

    public void moveTo(double x, double y, double z, double stopDistance) {
        send(String.format(Locale.ROOT,
            "{\"action\":\"move_to\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f,\"stop\":%.3f}",
            x, y, z, stopDistance));
    }

    public void lookAt(double x, double y, double z) {
        send(String.format(Locale.ROOT, "{\"action\":\"look_at\",\"x\":%.5f,\"y\":%.5f,\"z\":%.5f}", x, y, z));
    }

    private synchronized void send(String json) {
        if (writer == null) return;
        try {
            writer.write(json);
            writer.newLine();
            writer.flush();
        } catch (IOException ex) {
            profile.announce("proxy发送命令失败: " + ex.getMessage());
        }
    }

    private void readLoop() {
        try {
            String line;
            while ((line = reader.readLine()) != null) {
                handleLine(line);
            }
        } catch (IOException ex) {
            profile.announce("proxy输出读取失败: " + ex.getMessage());
        } finally {
            if (profile.isOnline()) {
                profile.setState(BotProfile.State.OFFLINE);
                profile.announce("pymcclient proxy 已退出");
            }
        }
    }

    private void handleLine(String line) {
        if (!line.startsWith("{")) {
            profile.announce("proxy: " + line);
            return;
        }
        String event = extractString(line, "event");
        if ("ready".equals(event)) {
            profile.setState(BotProfile.State.ONLINE);
            profile.announce("proxy会话已进入游戏，可以继续使用 /bot command");
        } else if ("state".equals(event)) {
            profile.setState(BotProfile.State.ONLINE);
            profile.setPosition(extractDouble(line, "x", profile.x()), extractDouble(line, "y", profile.y()), extractDouble(line, "z", profile.z()));
            profile.setRotation((float) extractDouble(line, "yaw", profile.yaw()), (float) extractDouble(line, "pitch", profile.pitch()));
        } else if ("message".equals(event)) {
            profile.announce(extractString(line, "message"));
        } else if ("error".equals(event)) {
            profile.announce("proxy错误: " + extractString(line, "type") + " " + extractString(line, "message"));
        } else if ("closed".equals(event)) {
            profile.setState(BotProfile.State.OFFLINE);
            profile.announce("proxy已关闭");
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

    private static String escape(String value) {
        return value.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n").replace("\r", "");
    }
}

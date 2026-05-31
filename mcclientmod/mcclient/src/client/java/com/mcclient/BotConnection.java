package com.mcclient;

import net.minecraft.SharedConstants;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.Vec3;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.PublicKey;
import java.security.SecureRandom;
import java.security.spec.X509EncodedKeySpec;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.zip.DataFormatException;
import java.util.zip.Inflater;
import javax.crypto.Cipher;
import javax.crypto.CipherInputStream;
import javax.crypto.CipherOutputStream;
import javax.crypto.SecretKey;
import javax.crypto.spec.SecretKeySpec;

public class BotConnection {
    private static final int DEFAULT_PORT = 25565;
    private static final int SOCKET_TIMEOUT_MS = 6000;
    private static final double FOLLOW_STOP_DISTANCE = 3.0;
    private static final double GOTO_STOP_DISTANCE = 0.45;

    private enum ProtocolPhase {
        LOGIN,
        CONFIGURATION,
        PLAY
    }

    private final BotProfile profile;
    private final AtomicBoolean running = new AtomicBoolean(false);
    private Socket socket;
    private DataInputStream input;
    private DataOutputStream output;
    private Thread worker;
    private boolean compressionEnabled;
    private Object protocolSession;
    private ProtocolPhase phase = ProtocolPhase.LOGIN;
    private BotPythonBridge pythonBridge;
    private BotProxyBridge proxyBridge;

    public BotConnection(BotProfile profile) {
        this.profile = profile;
    }

    public void login() {
        if (running.get()) {
            profile.announce("已经在连接中");
            return;
        }

        ServerEndpoint endpoint = currentEndpoint();
        if (endpoint == null) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("请先进入一个多人服务器，再使用 /bot login");
            return;
        }

        running.set(true);
        profile.setState(BotProfile.State.CONNECTING);
        profile.announce("正在尝试离线名连接 " + endpoint.host + ":" + endpoint.port);

        worker = new Thread(() -> runLogin(endpoint), "mcclient-bot-" + profile.name());
        worker.setDaemon(true);
        worker.start();
    }

    public void logout(String reason) {
        running.set(false);
        if (pythonBridge != null) {
            pythonBridge.stop();
            pythonBridge = null;
        }
        if (proxyBridge != null) {
            proxyBridge.stop();
            proxyBridge = null;
        }
        closeSocket();
        disconnectProtocolSession(reason == null ? "logout" : reason);
        profile.setState(BotProfile.State.OFFLINE);
        profile.announce(reason == null ? "已登出" : reason);
        profile.setTask(BotTask.idle());
    }

    public void tick() {
        BotTask task = profile.task();
        if (!profile.isOnline()) return;

        switch (task.type()) {
            case FOLLOW -> tickFollow(task);
            case FOLLOW_ENTITY -> tickFollowEntity(task);
            case GOTO -> tickGoto(task);
            case COLLECT -> tickCollect(task);
            case TRANSFER -> dropAll();
            case ANTIAFK -> tickAntiAfk();
            default -> {}
        }
    }

    public void chat(String message) {
        if (!ensureOnline("聊天")) return;
        if (proxyBridge != null) {
            proxyBridge.chat(message);
            profile.setLastMessage("proxy发送聊天/命令: " + message);
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.chat(message);
        }
        profile.setLastMessage("发送聊天: " + message);
    }

    public void move(double forward, double strafe, boolean jump, boolean sneak) {
        if (!ensureOnline("移动")) return;
        double speed = sneak ? 0.08 : 0.18;
        // Position is updated from bridge state after server sync, not local prediction.
        if (proxyBridge != null) {
            proxyBridge.move(forward, strafe, jump, speed);
        }
        if (pythonBridge != null) {
            pythonBridge.move(forward, strafe, jump, speed);
        }
        beginManualTask();
        profile.setLastMessage(String.format(Locale.ROOT, "手动移动 %.2f %.2f", forward, strafe));
    }

    public void look(float yawDelta, float pitchDelta) {
        if (!ensureOnline("转向")) return;
        float yaw = profile.yaw() + yawDelta;
        float pitch = Math.max(-90.0f, Math.min(90.0f, profile.pitch() + pitchDelta));
        profile.setRotation(yaw, pitch);
        if (pythonBridge != null) {
            pythonBridge.look(yawDelta, pitchDelta);
        }
        beginManualTask();
        profile.setLastMessage("手动转向");
    }

    public void attack() {
        attack(5.0);
    }

    public void attack(double range) {
        if (!ensureOnline("攻击")) return;
        if (pythonBridge != null) {
            pythonBridge.attackNearest(range);
        } else {
            profile.setLastMessage("攻击需要 pymcclient 桥接");
        }
        beginManualTask();
        profile.setLastMessage(String.format(Locale.ROOT, "瞄准并攻击 %.1f格内实体", range));
    }

    public void attackEntity(int entityId) {
        if (!ensureOnline("攻击实体")) return;
        if (pythonBridge != null) {
            pythonBridge.attackEntity(entityId);
            profile.setLastMessage("瞄准并攻击实体 " + entityId);
        } else {
            profile.setLastMessage("攻击实体需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void interactEntity(int entityId) {
        if (!ensureOnline("右键实体")) return;
        if (pythonBridge != null) {
            pythonBridge.interactEntity(entityId);
            profile.setLastMessage("瞄准并右键实体 " + entityId);
        } else {
            profile.setLastMessage("右键实体需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void lookAt(double x, double y, double z) {
        if (!ensureOnline("看向坐标")) return;
        if (proxyBridge != null) {
            proxyBridge.lookAt(x, y, z);
        }
        if (pythonBridge != null) {
            pythonBridge.lookAt(x, y, z);
        }
        double dx = x - profile.x();
        double dy = y - (profile.y() + 1.62);
        double dz = z - profile.z();
        double horizontal = Math.max(0.001, Math.sqrt(dx * dx + dz * dz));
        float yaw = (float) (Math.atan2(dz, dx) * 180.0 / Math.PI) - 90.0f;
        float pitch = (float) -Math.toDegrees(Math.atan2(dy, horizontal));
        profile.setRotation(yaw, Math.max(-90.0f, Math.min(90.0f, pitch)));
        beginManualTask();
        profile.setLastMessage(String.format(Locale.ROOT, "看向 %.1f %.1f %.1f", x, y, z));
    }

    public void respawn() {
        if (!ensureOnline("复活")) return;
        if (proxyBridge != null) {
            proxyBridge.respawn();
            profile.setLastMessage("proxy已发送复活请求");
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.respawn();
            profile.setLastMessage("已发送复活请求");
        } else {
            profile.setLastMessage("复活需要 pymcclient 桥接");
        }
    }

    public void use() {
        if (!ensureOnline("右键")) return;
        if (proxyBridge != null) {
            proxyBridge.use();
        }
        if (pythonBridge != null) {
            pythonBridge.use();
        }
        beginManualTask();
        profile.setLastMessage("右键请求已记录");
    }

    public void useBlock(int x, int y, int z, int face) {
        if (!ensureOnline("右键方块")) return;
        if (pythonBridge != null) {
            pythonBridge.useBlock(x, y, z, face);
            profile.setLastMessage(String.format(Locale.ROOT, "右键方块 %d %d %d face=%d", x, y, z, face));
        } else {
            profile.setLastMessage("右键方块需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void specialBlock(int x, int y, int z, int face) {
        if (!ensureOnline("使用特殊方块")) return;
        if (pythonBridge != null) {
            pythonBridge.specialBlock(x, y, z, face);
            profile.setLastMessage(String.format(Locale.ROOT, "使用特殊方块 %d %d %d face=%d", x, y, z, face));
        } else {
            profile.setLastMessage("使用特殊方块需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void getItemFromContainer(int slot) {
        if (!ensureOnline("从容器取物")) return;
        if (pythonBridge != null) {
            pythonBridge.getItemFromContainer(slot);
            profile.setLastMessage("从容器槽位 " + slot + " 取物");
        } else {
            profile.setLastMessage("从容器取物需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void clickContainer(int slot, int button, int mode) {
        if (!ensureOnline("点击容器")) return;
        if (pythonBridge != null) {
            pythonBridge.clickContainer(slot, button, mode);
            profile.setLastMessage(String.format(Locale.ROOT, "点击容器槽位 %d button=%d mode=%d", slot, button, mode));
        } else {
            profile.setLastMessage("点击容器需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void closeContainer() {
        if (!ensureOnline("关闭容器")) return;
        if (pythonBridge != null) {
            pythonBridge.closeContainer();
            profile.setLastMessage("关闭当前容器");
        } else {
            profile.setLastMessage("关闭容器需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void selectSlot(int slot) {
        if (!ensureOnline("切换槽位")) return;
        profile.setSelectedSlot(slot);
        if (pythonBridge != null) {
            pythonBridge.slot(slot);
        }
        profile.setLastMessage("选择快捷栏 " + slot);
    }

    public void requestInventory() {
        if (!ensureOnline("刷新背包")) return;
        if (pythonBridge != null) {
            pythonBridge.requestInventory();
        } else {
            profile.setLastMessage("背包UI需要 pymcclient 桥接");
        }
    }

    public void runFunction(String functionSpec, String args) {
        if (!ensureOnline("运行Python函数")) return;
        if (pythonBridge != null) {
            pythonBridge.runFunction(functionSpec, args);
            profile.setLastMessage("运行Python函数: " + functionSpec);
        } else {
            profile.setLastMessage("Python函数需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void stopFunction(boolean force) {
        if (!ensureOnline(force ? "强制停止Python函数" : "停止Python函数")) return;
        if (pythonBridge != null) {
            pythonBridge.stopFunction(force);
            profile.setLastMessage(force ? "强制停止Python函数请求已发送" : "停止Python函数请求已发送");
        } else {
            profile.setLastMessage("停止Python函数需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void startCpvp(String ignoreList) {
        startCpvp(ignoreList, false);
    }

    public void startCpvp(String ignoreList, boolean aggressive) {
        if (!ensureOnline("CPVP")) return;
        if (pythonBridge != null) {
            pythonBridge.startCpvp(ignoreList == null ? "" : ignoreList, aggressive);
            profile.setLastMessage(aggressive ? "CPVP已开启(激进)" : "CPVP已开启");
        } else {
            profile.setLastMessage("CPVP需要 pymcclient 桥接");
        }
        profile.setTask(BotTask.cpvp(ignoreList == null ? "" : ignoreList));
    }

    public void startPve(String ignoreList) {
        if (!ensureOnline("PVE")) return;
        if (pythonBridge != null) {
            pythonBridge.startPve(ignoreList == null ? "" : ignoreList);
            profile.setLastMessage("PVE已开启");
        } else {
            profile.setLastMessage("PVE需要 pymcclient 桥接");
        }
        profile.setTask(BotTask.pve(ignoreList == null ? "" : ignoreList));
    }

    public void stopCpvp() {
        if (!ensureOnline("停止CPVP")) return;
        if (pythonBridge != null) {
            pythonBridge.stopCpvp();
        }
        profile.setTask(BotTask.idle());
        profile.setLastMessage("CPVP已停止");
    }

    public void stopPve() {
        if (!ensureOnline("停止PVE")) return;
        if (pythonBridge != null) {
            pythonBridge.stopCpvp();
        }
        profile.setTask(BotTask.idle());
        profile.setLastMessage("PVE已停止");
    }

    public void dropAll() {
        if (!ensureOnline("丢物品")) return;
        if (pythonBridge != null) {
            pythonBridge.drop();
        }
        beginManualTask();
        profile.setLastMessage("丢物品请求已记录");
    }

    public void dropOne() {
        if (!ensureOnline("丢一个物品")) return;
        if (pythonBridge != null) {
            pythonBridge.dropOne();
            profile.setLastMessage("丢出一个物品请求");
        } else {
            profile.setLastMessage("丢一个物品需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void dig(String action, int x, int y, int z, int face) {
        if (!ensureOnline("挖掘")) return;
        if (pythonBridge != null) {
            pythonBridge.dig(action, x, y, z, face);
            profile.setLastMessage(String.format(Locale.ROOT, "挖掘%s %d %d %d face=%d", action, x, y, z, face));
        } else {
            profile.setLastMessage("挖掘需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void releaseUse() {
        if (!ensureOnline("松开右键")) return;
        if (pythonBridge != null) {
            pythonBridge.releaseUse();
            profile.setLastMessage("已松开使用键");
        } else {
            profile.setLastMessage("松开右键需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public void swapOffhand() {
        if (!ensureOnline("切换副手")) return;
        if (pythonBridge != null) {
            pythonBridge.swapOffhand();
            profile.setLastMessage("已请求切换副手");
        } else {
            profile.setLastMessage("切换副手需要 pymcclient 桥接");
        }
        beginManualTask();
    }

    public String attachProxyClient() {
        ServerEndpoint endpoint = currentEndpoint();
        if (endpoint == null) {
            return "§c请先进入一个多人服务器，再使用 /bot attach " + profile.name();
        }

        BotProxyBridge nextProxy = new BotProxyBridge(profile);
        profile.setState(BotProfile.State.CONNECTING);
        profile.announce("正在启动 pymcclient proxy -> " + endpoint.host + ":" + endpoint.port);
        if (!nextProxy.start(endpoint.host, endpoint.port)) {
            profile.setState(BotProfile.State.FAILED);
            return "§c启动 pymcclient proxy 失败";
        }

        BotOfflineClientLauncher.PreparedLaunch prepared =
            BotOfflineClientLauncher.prepare(profile.name(), nextProxy.host(), nextProxy.port());
        if (!prepared.ready()) {
            nextProxy.stop();
            profile.setState(BotProfile.State.FAILED);
            return prepared.message();
        }

        running.set(false);
        if (pythonBridge != null) {
            pythonBridge.stop();
            pythonBridge = null;
        }
        if (proxyBridge != null) {
            proxyBridge.stop();
        }
        closeSocket();
        disconnectProtocolSession("attach proxy");
        proxyBridge = nextProxy;
        profile.setTask(BotTask.manual());
        return BotOfflineClientLauncher.launch(prepared);
    }

    public void stopFollow() {
        if (pythonBridge != null) {
            pythonBridge.stopFollow();
        }
        profile.setTask(BotTask.idle());
        profile.setLastMessage("已停止跟随");
    }

    public void setDebug(boolean enabled) {
        if (pythonBridge != null) {
            pythonBridge.setDebug(enabled);
            profile.setLastMessage(enabled ? "已开启bot调试" : "已关闭bot调试");
        } else {
            profile.setLastMessage("调试信息需要 pymcclient 桥接");
        }
    }

    public void allowFly(boolean enabled) {
        if (pythonBridge != null) {
            pythonBridge.allowFly(enabled);
            profile.setLastMessage(enabled ? "已允许bot飞行" : "已关闭bot飞行");
        } else {
            profile.setLastMessage("allowfly需要 pymcclient 桥接");
        }
    }

    public void setPhysics(boolean enabled) {
        if (pythonBridge != null) {
            pythonBridge.setPhysics(enabled);
            profile.setLastMessage(enabled ? "已开启bot物理引擎" : "已关闭bot物理引擎");
        } else {
            profile.setLastMessage("physics需要 pymcclient 桥接");
        }
    }

    public void setSpeed(double speed) {
        if (pythonBridge != null) {
            pythonBridge.setSpeed(speed);
            profile.setLastMessage(String.format(Locale.ROOT, "移动速度已设置 %.2f", speed));
        } else {
            profile.setLastMessage("set_speed需要 pymcclient 桥接");
        }
    }

    public void flyTo(double x, double y, double z) {
        if (pythonBridge != null) {
            pythonBridge.flyTo(x, y, z);
            profile.setTask(BotTask.manual());
            profile.setLastMessage(String.format(Locale.ROOT, "fly前往 %.1f %.1f %.1f", x, y, z));
        } else {
            profile.setLastMessage("fly需要 pymcclient 桥接");
        }
    }

    public void goTo(double x, double y, double z) {
        profile.setTask(BotTask.goTo(x, y, z));
        if (proxyBridge != null) {
            proxyBridge.moveTo(x, y, z, GOTO_STOP_DISTANCE);
            profile.setLastMessage(String.format(Locale.ROOT, "proxy前往 %.1f %.1f %.1f", x, y, z));
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.followTo(x, y, z, GOTO_STOP_DISTANCE);
            profile.setLastMessage(String.format(Locale.ROOT, "A*前往 %.1f %.1f %.1f", x, y, z));
        } else {
            profile.setLastMessage("goto需要 pymcclient 桥接");
        }
    }

    private void beginManualTask() {
        if (pythonBridge != null) {
            pythonBridge.clearMovement();
        }
        profile.setTask(BotTask.manual());
    }

    private void tickFollow(BotTask task) {
        Minecraft client = Minecraft.getInstance();
        if (client.player == null) return;
        Player targetPlayer = resolveFollowTarget(client, task.targetName());
        if (targetPlayer == null) {
            profile.setLastMessage("跟随目标不在视野/世界中: " + task.targetName());
            return;
        }
        Vec3 target = targetPlayer.position();
        if (proxyBridge != null) {
            proxyBridge.moveTo(target.x, target.y, target.z, FOLLOW_STOP_DISTANCE);
            double dx = target.x - profile.x();
            double dy = target.y - profile.y();
            double dz = target.z - profile.z();
            double distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
            profile.setLastMessage(String.format(Locale.ROOT, "proxy跟随 距离 %.1f", distance));
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.followTo(target.x, target.y, target.z, FOLLOW_STOP_DISTANCE);
            double dx = target.x - profile.x();
            double dy = target.y - profile.y();
            double dz = target.z - profile.z();
            double distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (canOverwriteMovementStatus()) {
                profile.setLastMessage(String.format(Locale.ROOT, "A*跟随 距离 %.1f", distance));
            }
            return;
        }
        steerToward(target.x, target.y, target.z, FOLLOW_STOP_DISTANCE);
    }

    private Player resolveFollowTarget(Minecraft client, String targetName) {
        if (client.level == null || targetName == null || targetName.isBlank() || "主玩家".equals(targetName)) {
            return client.player;
        }
        for (Player player : client.level.players()) {
            if (player.getName().getString().equalsIgnoreCase(targetName)) {
                return player;
            }
        }
        return null;
    }

    private void tickFollowEntity(BotTask task) {
        if (task.targetName() == null) return;
        int entityId;
        try {
            entityId = Integer.parseInt(task.targetName());
        } catch (NumberFormatException ex) {
            profile.setLastMessage("实体跟随目标无效: " + task.targetName());
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.followEntity(entityId, FOLLOW_STOP_DISTANCE);
            if (canOverwriteMovementStatus()) {
                profile.setLastMessage("A*跟随实体 " + entityId);
            }
        } else {
            profile.setLastMessage("follow_entity 需要 pymcclient 桥接");
        }
    }

    private void tickGoto(BotTask task) {
        if (task.x() == null || task.y() == null || task.z() == null) return;
        if (proxyBridge != null) {
            proxyBridge.moveTo(task.x(), task.y(), task.z(), GOTO_STOP_DISTANCE);
            profile.setLastMessage(String.format(Locale.ROOT, "proxy前往 %.1f %.1f %.1f", task.x(), task.y(), task.z()));
            return;
        }
        if (pythonBridge != null) {
            pythonBridge.followTo(task.x(), task.y(), task.z(), GOTO_STOP_DISTANCE);
            double dx = task.x() - profile.x();
            double dy = task.y() - profile.y();
            double dz = task.z() - profile.z();
            double distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
            if (distance <= GOTO_STOP_DISTANCE) {
                pythonBridge.stopFollow();
                profile.setTask(BotTask.idle());
                profile.setLastMessage("A*已到达目标");
                return;
            }
            if (canOverwriteMovementStatus()) {
                profile.setLastMessage(String.format(Locale.ROOT, "A*前往 距离 %.1f", distance));
            }
            return;
        }
        steerToward(task.x(), task.y(), task.z(), GOTO_STOP_DISTANCE);
    }

    private void tickCollect(BotTask task) {
        profile.setLastMessage(String.format(Locale.ROOT, "正在拾取 %.1f格内物品", task.radius()));
    }

    private boolean canOverwriteMovementStatus() {
        String message = profile.lastMessage();
        if (message == null) return true;
        if (System.currentTimeMillis() - profile.lastMessageAt() > 1500L) return true;
        return !(message.contains("受阻")
            || message.contains("碰撞")
            || message.contains("无进展")
            || message.contains("无路径")
            || message.contains("等待同步")
            || message.contains("重新规划"));
    }

    private void tickAntiAfk() {
        long now = System.currentTimeMillis();
        if (now / 1000 % 4 == 0) {
            look(6.0f, 0.0f);
            move(0.15, 0.0, false, false);
        }
        profile.setLastMessage("防AFK运行中");
    }

    private void steerToward(double x, double y, double z, double stopDistance) {
        double dx = x - profile.x();
        double dy = y - profile.y();
        double dz = z - profile.z();
        double distance = Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (distance <= stopDistance) {
            profile.setLastMessage("已接近目标");
            return;
        }

        float yaw = (float) (Math.atan2(dz, dx) * 180.0 / Math.PI) - 90.0f;
        profile.setRotation(yaw, profile.pitch());
        double step = Math.min(0.28, distance);
        profile.setPosition(
            profile.x() + dx / distance * step,
            profile.y() + dy / distance * Math.min(0.12, Math.abs(dy)),
            profile.z() + dz / distance * step
        );
        if (pythonBridge != null) {
            pythonBridge.moveTo(profile.x(), profile.y(), profile.z());
        }
        profile.setLastMessage(String.format(Locale.ROOT, "移动中 距离 %.1f", distance));
    }

    private boolean ensureOnline(String action) {
        if (profile.isOnline()) return true;
        profile.setLastMessage(action + "需要先 /bot login " + profile.name());
        return false;
    }

    private void runLogin(ServerEndpoint endpoint) {
        if (tryPythonLogin(endpoint)) {
            return;
        }
        if (tryLibraryLogin(endpoint)) {
            return;
        }

        try {
            socket = new Socket();
            socket.connect(new InetSocketAddress(endpoint.host, endpoint.port), SOCKET_TIMEOUT_MS);
            socket.setSoTimeout(SOCKET_TIMEOUT_MS);
            input = new DataInputStream(socket.getInputStream());
            output = new DataOutputStream(socket.getOutputStream());
            phase = ProtocolPhase.LOGIN;
            compressionEnabled = false;
            profile.announce("TCP已连接，正在发送握手");

            sendHandshake(endpoint);
            sendLoginStart();
            profile.announce("离线登录包已发送，等待服务器回应");

            while (running.get() && socket != null && !socket.isClosed()) {
                try {
                    int packetLength = readVarInt(input);
                    if (packetLength < 0) break;
                    byte[] payload = input.readNBytes(packetLength);
                    if (payload.length < packetLength) break;
                    handleIncomingPayload(decodePayload(payload));
                } catch (SocketTimeoutException timeout) {
                    if (phase == ProtocolPhase.PLAY || profile.state() == BotProfile.State.ONLINE) {
                        profile.setLastMessage("Play阶段等待服务器包");
                        continue;
                    }
                    throw timeout;
                }
            }
            if (running.get() && profile.state() == BotProfile.State.CONNECTING) {
                profile.setState(BotProfile.State.FAILED);
                profile.announce("连接已断开，但没有收到登录成功包");
            }
        } catch (SocketTimeoutException ex) {
            if (profile.state() == BotProfile.State.ONLINE || phase == ProtocolPhase.PLAY) {
                profile.setLastMessage("Play阶段等待服务器包");
                return;
            }
            profile.setState(BotProfile.State.FAILED);
            profile.announce("登录阶段超时：服务器没有继续回应，可能拒绝离线名或需要完整正版协议");
        } catch (IOException ex) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("连接失败: " + ex.getMessage());
        } finally {
            if (profile.state() == BotProfile.State.FAILED) {
                running.set(false);
            }
            if (!running.get()) {
                closeSocket();
            }
        }
    }

    private boolean tryPythonLogin(ServerEndpoint endpoint) {
        pythonBridge = new BotPythonBridge(profile);
        if (!pythonBridge.start(endpoint.host, endpoint.port)) {
            pythonBridge = null;
            return false;
        }
        profile.announce("正在通过 pymcclient 登录");
        while (running.get() && pythonBridge != null) {
            try {
                Thread.sleep(250L);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
                break;
            }
            if (profile.state() == BotProfile.State.FAILED || profile.state() == BotProfile.State.OFFLINE) {
                running.set(false);
                return true;
            }
        }
        return true;
    }

    private boolean tryLibraryLogin(ServerEndpoint endpoint) {
        try {
            profile.announce("正在使用 MCProtocolLib 连接 " + endpoint.host + ":" + endpoint.port);

            Class<?> protocolClass = Class.forName("org.geysermc.mcprotocollib.protocol.MinecraftProtocol");
            Object protocol = protocolClass.getConstructor(String.class).newInstance(profile.name());

            Class<?> factoryClass = Class.forName("org.geysermc.mcprotocollib.network.factory.ClientNetworkSessionFactory");
            Object factory = factoryClass.getMethod("factory").invoke(null);
            try {
                factory = invokeFluent(factory, "setAddress", endpoint.host, endpoint.port);
            } catch (ReflectiveOperationException ex) {
                factory = invokeFluent(factory, "setAddress", new InetSocketAddress(endpoint.host, endpoint.port));
            }
            factory = invokeFluent(factory, "setProtocol", protocol);
            protocolSession = invokeByName(factory, "create");

            invokeByName(protocolSession, "connect");
            profile.announce("MCProtocolLib 已发起连接，等待进入服务器");

            long deadline = System.currentTimeMillis() + SOCKET_TIMEOUT_MS;
            while (running.get() && System.currentTimeMillis() < deadline) {
                if (isProtocolSessionConnected()) {
                    profile.setState(BotProfile.State.ONLINE);
                    profile.announce("MCProtocolLib 连接成功；后续移动/背包控制将继续走协议库扩展");
                    waitForLibraryDisconnect();
                    return true;
                }
                Thread.sleep(50L);
            }

            if (running.get()) {
                profile.setState(BotProfile.State.FAILED);
                profile.announce("MCProtocolLib 连接超时，服务器可能拒绝离线名或需要正版登录");
                running.set(false);
            }
            disconnectProtocolSession("timeout");
            return true;
        } catch (ClassNotFoundException ex) {
            profile.announce("没有找到 MCProtocolLib，回退到内置简易连接");
            return false;
        } catch (ReflectiveOperationException | InterruptedException ex) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("MCProtocolLib 调用失败，回退到内置加密连接: " + describeException(ex));
            disconnectProtocolSession("mcprotocollib failed");
            return false;
        }
    }

    private void waitForLibraryDisconnect() throws InterruptedException {
        while (running.get() && isProtocolSessionConnected()) {
            Thread.sleep(250L);
        }
        if (running.get()) {
            profile.setState(BotProfile.State.OFFLINE);
            profile.announce("MCProtocolLib 连接已断开");
            running.set(false);
        }
    }

    private boolean isProtocolSessionConnected() {
        if (protocolSession == null) return false;
        try {
            Object value = invokeByName(protocolSession, "isConnected");
            return value instanceof Boolean connected && connected;
        } catch (ReflectiveOperationException ex) {
            return false;
        }
    }

    private void disconnectProtocolSession(String reason) {
        if (protocolSession == null) return;
        try {
            invokeByName(protocolSession, "disconnect", reason);
        } catch (ReflectiveOperationException ignored) {
            try {
                invokeByName(protocolSession, "disconnect");
            } catch (ReflectiveOperationException ignoredAgain) {
            }
        }
        protocolSession = null;
    }

    private static Object invokeByName(Object target, String name, Object... args) throws ReflectiveOperationException {
        if (target == null) {
            throw new NoSuchMethodException("target is null for " + name);
        }
        for (java.lang.reflect.Method method : target.getClass().getMethods()) {
            if (!method.getName().equals(name) || method.getParameterCount() != args.length) continue;
            try {
                return method.invoke(target, args);
            } catch (java.lang.reflect.InvocationTargetException ex) {
                throw ex;
            } catch (IllegalArgumentException ignored) {
                // Try the next overload.
            }
        }
        throw new NoSuchMethodException(target.getClass().getName() + "." + name);
    }

    private static Object invokeFluent(Object target, String name, Object... args) throws ReflectiveOperationException {
        Object result = invokeByName(target, name, args);
        return result == null ? target : result;
    }

    private static String describeException(Throwable throwable) {
        Throwable current = throwable;
        if (throwable instanceof java.lang.reflect.InvocationTargetException invocation && invocation.getTargetException() != null) {
            current = invocation.getTargetException();
        }
        String message = current.getMessage();
        if (message == null || message.isBlank()) {
            message = current.toString();
        }
        return current.getClass().getSimpleName() + ": " + message;
    }

    private void handleIncomingPayload(byte[] payload) throws IOException {
        if (phase == ProtocolPhase.LOGIN) {
            handleLoginPayload(payload);
        } else if (phase == ProtocolPhase.CONFIGURATION) {
            handleConfigurationPayload(payload);
        } else {
            handlePlayPayload(payload);
        }
    }

    private void handleLoginPayload(byte[] payload) throws IOException {
        if (payload.length == 0) return;
        VarIntResult packetId = readVarInt(payload, 0);
        int id = packetId.value;
        if (id == 0x00) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("服务器拒绝离线 bot，可能需要正版登录");
            running.set(false);
            closeSocket();
        } else if (id == 0x01) {
            handleEncryptionRequest(payload, packetId.bytesRead);
        } else if (id == 0x02) {
            profile.announce("收到登录成功包，发送确认并进入配置阶段");
            sendLoginAcknowledged();
            phase = ProtocolPhase.CONFIGURATION;
            sendClientSettings();
            profile.announce("已发送客户端设置，等待配置阶段完成");
        } else if (id == 0x03) {
            compressionEnabled = true;
            profile.announce("服务器启用了压缩，已切换压缩包解析");
        }
    }

    private void handleConfigurationPayload(byte[] payload) throws IOException {
        if (payload.length == 0) return;
        VarIntResult packetId = readVarInt(payload, 0);
        int id = packetId.value;

        if (id == 0x02) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("配置阶段被服务器断开");
            running.set(false);
            closeSocket();
        } else if (id == 0x00) {
            ByteReader reader = new ByteReader(payload, packetId.bytesRead);
            sendCookieResponse(reader.readString(), null);
            profile.announce("已回应配置 Cookie 请求");
        } else if (id == 0x03) {
            sendConfigurationFinished();
            phase = ProtocolPhase.PLAY;
            profile.setState(BotProfile.State.ONLINE);
            profile.announce("配置阶段完成，已进入游戏协议阶段");
        } else if (id == 0x04) {
            ByteReader reader = new ByteReader(payload, packetId.bytesRead);
            sendConfigurationKeepAlive(reader.readLong());
        } else if (id == 0x05) {
            ByteReader reader = new ByteReader(payload, packetId.bytesRead);
            sendConfigurationPong(reader.readInt());
        } else if (id == 0x0E) {
            sendKnownPacksResponse();
            profile.announce("已回应服务器资源包/数据包列表");
        } else {
            profile.setLastMessage("配置阶段收到包 0x" + Integer.toHexString(id));
        }
    }

    private void handlePlayPayload(byte[] payload) throws IOException {
        if (payload.length == 0) return;
        VarIntResult packetId = readVarInt(payload, 0);
        int id = packetId.value;
        ByteReader reader = new ByteReader(payload, packetId.bytesRead);
        if (id == 0x2B) {
            sendPlayKeepAlive(reader.readLong());
            profile.setLastMessage("已回应Play KeepAlive");
        } else if (id == 0x46) {
            int teleportId = reader.readVarIntValue();
            double x = reader.readDouble();
            double y = reader.readDouble();
            double z = reader.readDouble();
            double dx = reader.readDouble();
            double dy = reader.readDouble();
            double dz = reader.readDouble();
            float yaw = reader.readFloat();
            float pitch = reader.readFloat();
            reader.readInt(); // relative flags
            sendTeleportConfirm(teleportId);
            profile.setPosition(x + dx, y + dy, z + dz);
            profile.setRotation(yaw, pitch);
            profile.announce(String.format(Locale.ROOT, "已确认服务器传送 %.1f %.1f %.1f", profile.x(), profile.y(), profile.z()));
        } else if (id == 0x66) {
            profile.setHealth(reader.readFloat());
        } else if (id == 0x67) {
            profile.setSelectedSlot(reader.readVarIntValue());
        } else if (id == 0x20) {
            profile.setState(BotProfile.State.OFFLINE);
            profile.announce("服务器断开了 bot");
            running.set(false);
            closeSocket();
        } else {
            profile.setLastMessage("游戏阶段收到包 0x" + Integer.toHexString(id));
        }
    }

    private void handleEncryptionRequest(byte[] payload, int offset) throws IOException {
        try {
            ByteReader reader = new ByteReader(payload, offset);
            String serverId = reader.readString();
            byte[] publicKeyBytes = reader.readByteArray();
            byte[] verifyToken = reader.readByteArray();

            byte[] sharedSecret = new byte[16];
            new SecureRandom().nextBytes(sharedSecret);

            PublicKey publicKey = KeyFactory.getInstance("RSA")
                .generatePublic(new X509EncodedKeySpec(publicKeyBytes));
            byte[] encryptedSecret = rsaEncrypt(publicKey, sharedSecret);
            byte[] encryptedToken = rsaEncrypt(publicKey, verifyToken);

            PacketBuilder response = new PacketBuilder();
            response.writeVarInt(1);
            response.writeByteArray(encryptedSecret);
            response.writeByteArray(encryptedToken);
            writePacket(response);
            enableEncryption(sharedSecret);

            profile.announce("已完成登录加密握手" + (serverId.isBlank() ? "" : " serverId=" + serverId));
        } catch (GeneralSecurityException ex) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("登录加密失败: " + ex.getMessage());
            running.set(false);
            closeSocket();
        }
    }

    private static byte[] rsaEncrypt(PublicKey publicKey, byte[] value) throws GeneralSecurityException {
        Cipher cipher = Cipher.getInstance("RSA/ECB/PKCS1Padding");
        cipher.init(Cipher.ENCRYPT_MODE, publicKey);
        return cipher.doFinal(value);
    }

    private void enableEncryption(byte[] sharedSecret) throws GeneralSecurityException, IOException {
        SecretKey key = new SecretKeySpec(sharedSecret, "AES");
        Cipher decrypt = Cipher.getInstance("AES/CFB8/NoPadding");
        decrypt.init(Cipher.DECRYPT_MODE, key, new javax.crypto.spec.IvParameterSpec(sharedSecret));
        Cipher encrypt = Cipher.getInstance("AES/CFB8/NoPadding");
        encrypt.init(Cipher.ENCRYPT_MODE, key, new javax.crypto.spec.IvParameterSpec(sharedSecret));

        input = new DataInputStream(new CipherInputStream(socket.getInputStream(), decrypt));
        output = new DataOutputStream(new CipherOutputStream(socket.getOutputStream(), encrypt));
    }

    private byte[] decodePayload(byte[] payload) throws IOException {
        if (!compressionEnabled) return payload;
        VarIntResult dataLength = readVarInt(payload, 0);
        if (dataLength.value == 0) {
            byte[] result = new byte[payload.length - dataLength.bytesRead];
            System.arraycopy(payload, dataLength.bytesRead, result, 0, result.length);
            return result;
        }

        Inflater inflater = new Inflater();
        inflater.setInput(payload, dataLength.bytesRead, payload.length - dataLength.bytesRead);
        byte[] result = new byte[dataLength.value];
        try {
            int inflated = inflater.inflate(result);
            if (inflated != dataLength.value) {
                throw new IOException("压缩包长度不匹配");
            }
            return result;
        } catch (DataFormatException ex) {
            throw new IOException("压缩包解析失败: " + ex.getMessage(), ex);
        } finally {
            inflater.end();
        }
    }

    private void sendHandshake(ServerEndpoint endpoint) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(0);
        packet.writeVarInt(SharedConstants.getCurrentVersion().protocolVersion());
        packet.writeString(endpoint.host);
        packet.writeShort(endpoint.port);
        packet.writeVarInt(2);
        writePacket(packet);
    }

    private void sendLoginStart() throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(0);
        packet.writeString(profile.name());
        packet.writeUuid(offlineUuid(profile.name()));
        writePacket(packet);
    }

    private void sendLoginAcknowledged() {
        try {
            PacketBuilder packet = new PacketBuilder();
            packet.writeVarInt(3);
            writePacket(packet);
        } catch (IOException ex) {
            profile.setState(BotProfile.State.FAILED);
            profile.announce("发送登录确认失败: " + ex.getMessage());
            running.set(false);
            closeSocket();
        }
    }

    private void sendConfigurationFinished() throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(3);
        writePacket(packet);
    }

    private void sendClientSettings() throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(0);
        packet.writeString("zh_cn");
        packet.writeByte(10);
        packet.writeVarInt(0);
        packet.writeBoolean(true);
        packet.writeByte(0x7F);
        packet.writeVarInt(1);
        packet.writeBoolean(false);
        packet.writeBoolean(true);
        packet.writeVarInt(0);
        writePacket(packet);
    }

    private void sendCookieResponse(String key, byte[] value) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(1);
        packet.writeString(key);
        packet.writeBoolean(value != null);
        if (value != null) {
            packet.writeByteArray(value);
        }
        writePacket(packet);
    }

    private void sendConfigurationKeepAlive(long id) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(4);
        packet.writeLong(id);
        writePacket(packet);
    }

    private void sendConfigurationPong(int id) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(5);
        packet.writeInt(id);
        writePacket(packet);
    }

    private void sendKnownPacksResponse() throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(7);
        packet.writeVarInt(0);
        writePacket(packet);
    }

    private void sendPlayKeepAlive(long id) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(0x1B);
        packet.writeLong(id);
        writePacket(packet);
    }

    private void sendTeleportConfirm(int id) throws IOException {
        PacketBuilder packet = new PacketBuilder();
        packet.writeVarInt(0x00);
        packet.writeVarInt(id);
        writePacket(packet);
    }

    private void writePacket(PacketBuilder packet) throws IOException {
        byte[] body = packet.toByteArray();
        if (compressionEnabled) {
            PacketBuilder compressedWrapper = new PacketBuilder();
            compressedWrapper.writeVarInt(0);
            compressedWrapper.writeBytes(body);
            body = compressedWrapper.toByteArray();
        }
        writeVarInt(output, body.length);
        output.write(body);
        output.flush();
    }

    private static UUID offlineUuid(String name) {
        return UUID.nameUUIDFromBytes(("OfflinePlayer:" + name).getBytes(StandardCharsets.UTF_8));
    }

    private static ServerEndpoint currentEndpoint() {
        Minecraft client = Minecraft.getInstance();
        ServerData data = client.getCurrentServer();
        if (data == null || data.ip == null || data.ip.isBlank()) {
            return null;
        }
        return ServerEndpoint.parse(data.ip);
    }

    private void closeSocket() {
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) {
        }
        socket = null;
        input = null;
        output = null;
    }

    private static int readVarInt(DataInputStream in) throws IOException {
        int value = 0;
        int position = 0;
        while (true) {
            int current = in.read();
            if (current < 0) return -1;
            value |= (current & 0x7F) << position;
            if ((current & 0x80) == 0) return value;
            position += 7;
            if (position >= 32) throw new IOException("VarInt too big");
        }
    }

    private static void writeVarInt(DataOutputStream out, int value) throws IOException {
        while ((value & -128) != 0) {
            out.writeByte(value & 127 | 128);
            value >>>= 7;
        }
        out.writeByte(value);
    }

    private static VarIntResult readVarInt(byte[] data, int offset) throws IOException {
        int value = 0;
        int position = 0;
        int index = offset;
        while (index < data.length) {
            int current = data[index++] & 0xFF;
            value |= (current & 0x7F) << position;
            if ((current & 0x80) == 0) {
                return new VarIntResult(value, index - offset);
            }
            position += 7;
            if (position >= 32) throw new IOException("VarInt too big");
        }
        throw new IOException("VarInt truncated");
    }

    private record VarIntResult(int value, int bytesRead) {
    }

    private record ServerEndpoint(String host, int port) {
        static ServerEndpoint parse(String raw) {
            String value = raw.trim();
            int colon = value.lastIndexOf(':');
            if (colon > 0 && colon < value.length() - 1) {
                try {
                    return new ServerEndpoint(value.substring(0, colon), Integer.parseInt(value.substring(colon + 1)));
                } catch (NumberFormatException ignored) {
                    return new ServerEndpoint(value, DEFAULT_PORT);
                }
            }
            return new ServerEndpoint(value, DEFAULT_PORT);
        }
    }

    private static class PacketBuilder {
        private final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        private final DataOutputStream out = new DataOutputStream(bytes);

        void writeVarInt(int value) throws IOException {
            while ((value & -128) != 0) {
                out.writeByte(value & 127 | 128);
                value >>>= 7;
            }
            out.writeByte(value);
        }

        void writeString(String value) throws IOException {
            byte[] data = value.getBytes(StandardCharsets.UTF_8);
            writeVarInt(data.length);
            out.write(data);
        }

        void writeByteArray(byte[] value) throws IOException {
            writeVarInt(value.length);
            out.write(value);
        }

        void writeBoolean(boolean value) throws IOException {
            out.writeBoolean(value);
        }

        void writeByte(int value) throws IOException {
            out.writeByte(value);
        }

        void writeShort(int value) throws IOException {
            out.writeShort(value);
        }

        void writeInt(int value) throws IOException {
            out.writeInt(value);
        }

        void writeLong(long value) throws IOException {
            out.writeLong(value);
        }

        void writeUuid(UUID uuid) throws IOException {
            out.writeLong(uuid.getMostSignificantBits());
            out.writeLong(uuid.getLeastSignificantBits());
        }

        void writeBytes(byte[] value) throws IOException {
            out.write(value);
        }

        byte[] toByteArray() throws IOException {
            out.flush();
            return bytes.toByteArray();
        }
    }

    private static class ByteReader {
        private final byte[] data;
        private int offset;

        ByteReader(byte[] data, int offset) {
            this.data = data;
            this.offset = offset;
        }

        String readString() throws IOException {
            int length = readVarInt();
            ensureAvailable(length);
            String value = new String(data, offset, length, StandardCharsets.UTF_8);
            offset += length;
            return value;
        }

        byte[] readByteArray() throws IOException {
            int length = readVarInt();
            ensureAvailable(length);
            byte[] value = new byte[length];
            System.arraycopy(data, offset, value, 0, length);
            offset += length;
            return value;
        }

        int readInt() throws IOException {
            ensureAvailable(4);
            int value = ((data[offset] & 0xFF) << 24)
                | ((data[offset + 1] & 0xFF) << 16)
                | ((data[offset + 2] & 0xFF) << 8)
                | (data[offset + 3] & 0xFF);
            offset += 4;
            return value;
        }

        long readLong() throws IOException {
            ensureAvailable(8);
            long value = 0L;
            for (int i = 0; i < 8; i++) {
                value = (value << 8) | (data[offset + i] & 0xFFL);
            }
            offset += 8;
            return value;
        }

        private int readVarInt() throws IOException {
            VarIntResult result = BotConnection.readVarInt(data, offset);
            offset += result.bytesRead;
            return result.value;
        }

        int readVarIntValue() throws IOException {
            return readVarInt();
        }

        private void ensureAvailable(int length) throws IOException {
            if (length < 0 || offset + length > data.length) {
                throw new IOException("登录包字段长度无效");
            }
        }

        double readDouble() throws IOException {
            return Double.longBitsToDouble(readLong());
        }

        float readFloat() throws IOException {
            return Float.intBitsToFloat(readInt());
        }
    }
}

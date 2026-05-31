package com.mcclient;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.chat.Component;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.ConcurrentLinkedQueue;

public final class XBotControlServer {
    private static final XBotControlServer INSTANCE = new XBotControlServer();

    private final ConcurrentLinkedQueue<JsonObject> pending = new ConcurrentLinkedQueue<>();
    private boolean started;
    private Vec3 gotoTarget;
    private String followName;
    private int followEntityId = -1;
    private boolean allowFly;

    private XBotControlServer() {
    }

    public static XBotControlServer getInstance() {
        return INSTANCE;
    }

    public void startIfConfigured() {
        if (started || !Boolean.getBoolean("mcclient.xbot")) return;
        started = true;
        int port = Integer.getInteger("mcclient.xbot.port", 0);
        Thread thread = new Thread(() -> listen(port), "mcclient-xbot-control");
        thread.setDaemon(true);
        thread.start();
        ClientTickEvents.END_CLIENT_TICK.register(this::tick);
    }

    private void listen(int port) {
        try (ServerSocket server = new ServerSocket(port, 1, InetAddress.getLoopbackAddress())) {
            while (true) {
                Socket socket = server.accept();
                Thread client = new Thread(() -> handle(socket), "mcclient-xbot-client");
                client.setDaemon(true);
                client.start();
            }
        } catch (IOException ex) {
            Mcclient.LOGGER.warn("xbot control server stopped", ex);
        }
    }

    private void handle(Socket socket) {
        try (socket;
             BufferedReader reader = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8));
             BufferedWriter writer = new BufferedWriter(new OutputStreamWriter(socket.getOutputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                JsonObject request = JsonParser.parseString(line).getAsJsonObject();
                pending.add(request);
                writer.write("{\"ok\":true,\"message\":\"queued\"}");
                writer.newLine();
                writer.flush();
            }
        } catch (Exception ignored) {
        }
    }

    private void tick(Minecraft client) {
        JsonObject request = pending.poll();
        while (request != null) {
            execute(client, request);
            request = pending.poll();
        }
        tickGoto(client);
    }

    private void execute(Minecraft client, JsonObject request) {
        if (client.player == null) return;
        String action = request.has("action") ? request.get("action").getAsString() : "";
        switch (action) {
            case "chat" -> client.player.connection.sendChat(request.get("message").getAsString());
            case "command" -> client.player.connection.sendCommand(request.get("command").getAsString().replaceFirst("^/", ""));
            case "goto", "fly" -> {
                gotoTarget = new Vec3(num(request, "x"), num(request, "y"), num(request, "z"));
                followName = null;
                followEntityId = -1;
            }
            case "follow" -> {
                followName = request.has("player") ? request.get("player").getAsString() : null;
                followEntityId = -1;
                gotoTarget = null;
            }
            case "follow_entity" -> {
                followEntityId = (int) num(request, "entityId");
                followName = null;
                gotoTarget = null;
            }
            case "allowfly" -> allowFly = bool(request, "enabled");
            case "stop", "unfollow" -> {
                gotoTarget = null;
                followName = null;
                followEntityId = -1;
                releaseMovement(client);
            }
            case "lookat" -> lookAt(client, num(request, "x"), num(request, "y"), num(request, "z"));
            case "use" -> tapUse(client);
            case "attack", "dig_start" -> tapAttack(client);
            case "attackid" -> {
                Entity entity = entityById(client, (int) num(request, "entityId"));
                if (entity != null) lookAt(client, entity.getX(), entity.getY() + entity.getBbHeight() * 0.5, entity.getZ());
                tapAttack(client);
            }
            case "interact" -> {
                Entity entity = entityById(client, (int) num(request, "entityId"));
                if (entity != null) lookAt(client, entity.getX(), entity.getY() + entity.getBbHeight() * 0.5, entity.getZ());
                tapUse(client);
            }
            case "releaseuse", "dig_stop", "dig_abort" -> {
                client.options.keyUse.setDown(false);
                client.options.keyAttack.setDown(false);
            }
            case "useblock", "specialblock" -> useBlock(client, request);
            case "slot" -> client.player.getInventory().setSelectedSlot((int) num(request, "slot"));
            case "drop", "dropone" -> client.player.drop(bool(request, "all"));
            case "respawn" -> client.player.respawn();
            case "closecontainer" -> client.player.closeContainer();
            default -> {
            }
        }
    }

    private void tickGoto(Minecraft client) {
        if (followName != null && client.level != null && client.player != null) {
            String expected = followName.isBlank() ? null : followName;
            Player target = null;
            for (Player player : client.level.players()) {
                if (player == client.player) continue;
                if (expected == null || player.getName().getString().equalsIgnoreCase(expected)) {
                    target = player;
                    break;
                }
            }
            if (target != null) gotoTarget = target.position();
        }
        if (followEntityId >= 0) {
            Entity entity = entityById(client, followEntityId);
            if (entity != null) gotoTarget = entity.position();
        }
        if (gotoTarget == null || client.player == null) return;
        Vec3 pos = client.player.position();
        Vec3 delta = gotoTarget.subtract(pos);
        if (delta.length() < 1.0) {
            gotoTarget = null;
            releaseMovement(client);
            return;
        }
        lookAt(client, gotoTarget.x, gotoTarget.y, gotoTarget.z);
        client.options.keyUp.setDown(true);
        client.options.keyJump.setDown(delta.y > 0.8);
        client.options.keyShift.setDown(allowFly && delta.y < -0.8);
    }

    private void releaseMovement(Minecraft client) {
        client.options.keyUp.setDown(false);
        client.options.keyJump.setDown(false);
        client.options.keyShift.setDown(false);
    }

    private void lookAt(Minecraft client, double x, double y, double z) {
        if (client.player == null) return;
        Vec3 eye = client.player.getEyePosition();
        double dx = x - eye.x;
        double dy = y - eye.y;
        double dz = z - eye.z;
        double horizontal = Math.max(0.001, Math.sqrt(dx * dx + dz * dz));
        float yaw = (float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0);
        float pitch = (float) -Math.toDegrees(Math.atan2(dy, horizontal));
        client.player.setYRot(yaw);
        client.player.setXRot(Math.max(-90.0f, Math.min(90.0f, pitch)));
    }

    private void tapUse(Minecraft client) {
        client.options.keyUse.setDown(true);
        client.execute(() -> client.options.keyUse.setDown(false));
    }

    private void tapAttack(Minecraft client) {
        client.options.keyAttack.setDown(true);
        client.execute(() -> client.options.keyAttack.setDown(false));
    }

    private Entity entityById(Minecraft client, int entityId) {
        return client.level == null ? null : client.level.getEntity(entityId);
    }

    private void useBlock(Minecraft client, JsonObject request) {
        int x = (int) num(request, "x");
        int y = (int) num(request, "y");
        int z = (int) num(request, "z");
        int face = request.has("face") ? request.get("face").getAsInt() : Direction.UP.ordinal();
        lookAt(client, x + 0.5, y + 0.5, z + 0.5);
        if (client.gameMode != null && client.player != null) {
            Direction direction = Direction.values()[Math.max(0, Math.min(Direction.values().length - 1, face))];
            BlockHitResult hit = new BlockHitResult(new Vec3(x + 0.5, y + 0.5, z + 0.5), direction, new BlockPos(x, y, z), false);
            client.gameMode.useItemOn(client.player, InteractionHand.MAIN_HAND, hit);
        } else {
            tapUse(client);
        }
    }

    private static double num(JsonObject object, String key) {
        return object.has(key) ? object.get(key).getAsDouble() : 0.0;
    }

    private static boolean bool(JsonObject object, String key) {
        return object.has(key) && object.get(key).getAsBoolean();
    }
}

package com.mcclient;

import com.google.gson.JsonObject;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

public class XBotManager {
    private static XBotManager instance;
    private final Map<String, XBotProfile> bots = new LinkedHashMap<>();
    private int nextPort = 39200;

    public static XBotManager getInstance() {
        if (instance == null) instance = new XBotManager();
        return instance;
    }

    public Collection<XBotProfile> all() {
        return bots.values();
    }

    public String launch(String name) {
        String key = normalize(name);
        XBotProfile existing = bots.get(key);
        if (existing != null && existing.process() != null && existing.process().isAlive()) {
            return "§e/xbot 已存在: §f" + existing.summary();
        }
        XBotProfile profile = new XBotProfile(name, nextPort++);
        bots.put(key, profile);
        XBotLauncher.LaunchResult result = XBotLauncher.launch(name, profile.port());
        profile.setLastMessage(result.message());
        if (!result.ok()) {
            profile.setState(XBotProfile.State.FAILED);
            return result.message();
        }
        profile.setProcess(result.process());
        profile.setState(XBotProfile.State.CONNECTING);
        return result.message();
    }

    public String logout(String name) {
        XBotProfile profile = get(name);
        if (profile == null) return missing(name);
        if (profile.process() != null) profile.process().destroy();
        profile.setState(XBotProfile.State.OFFLINE);
        profile.setLastMessage("已关闭进程");
        return "§e已关闭 xbot: §f" + profile.name();
    }

    public String listStatus() {
        if (bots.isEmpty()) return "§7还没有 xbot，使用 §f/xbot launch <name>";
        StringBuilder builder = new StringBuilder("§7XBot列表:");
        for (XBotProfile profile : bots.values()) {
            refresh(profile);
            builder.append("\n").append(profile.summary());
        }
        return builder.toString();
    }

    public String status(String name) {
        XBotProfile profile = get(name);
        if (profile == null) return missing(name);
        refresh(profile);
        return profile.summary();
    }

    public String action(String name, String action) {
        return send(name, object(action));
    }

    public String text(String name, String action, String key, String value) {
        JsonObject json = object(action);
        json.addProperty(key, value);
        return send(name, json);
    }

    public String integer(String name, String action, String key, int value) {
        JsonObject json = object(action);
        json.addProperty(key, value);
        return send(name, json);
    }

    public String chat(String name, String message) {
        JsonObject json = object("chat");
        json.addProperty("message", message);
        return send(name, json);
    }

    public String command(String name, String command) {
        JsonObject json = object("command");
        json.addProperty("command", command);
        return send(name, json);
    }

    public String setBoolean(String name, String action, boolean enabled) {
        JsonObject json = object(action);
        json.addProperty("enabled", enabled);
        return send(name, json);
    }

    public String position(String name, String action, double x, double y, double z) {
        JsonObject json = object(action);
        json.addProperty("x", x);
        json.addProperty("y", y);
        json.addProperty("z", z);
        return send(name, json);
    }

    public String block(String name, String action, int x, int y, int z, int face) {
        JsonObject json = object(action);
        json.addProperty("x", x);
        json.addProperty("y", y);
        json.addProperty("z", z);
        json.addProperty("face", face);
        return send(name, json);
    }

    public String slot(String name, int slot) {
        JsonObject json = object("slot");
        json.addProperty("slot", slot);
        return send(name, json);
    }

    public String drop(String name, boolean all) {
        JsonObject json = object(all ? "drop" : "dropone");
        json.addProperty("all", all);
        return send(name, json);
    }

    private String send(String name, JsonObject json) {
        XBotProfile profile = get(name);
        if (profile == null) return missing(name);
        refresh(profile);
        if (profile.state() == XBotProfile.State.OFFLINE || profile.state() == XBotProfile.State.FAILED) {
            return "§c" + profile.name() + " 未在线: " + profile.lastMessage();
        }
        try (Socket socket = new Socket(InetAddress.getLoopbackAddress(), profile.port());
             BufferedWriter writer = new BufferedWriter(new OutputStreamWriter(socket.getOutputStream(), StandardCharsets.UTF_8));
             BufferedReader reader = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8))) {
            writer.write(json.toString());
            writer.newLine();
            writer.flush();
            String response = reader.readLine();
            profile.setState(XBotProfile.State.ONLINE);
            profile.setLastMessage(response == null ? "命令已发送" : response);
            return "§a已发送给 xbot " + profile.name() + ": §f" + json.get("action").getAsString();
        } catch (Exception ex) {
            profile.setState(XBotProfile.State.CONNECTING);
            profile.setLastMessage("连接控制端口失败: " + ex.getMessage());
            return "§c连接 xbot 失败: " + ex.getMessage();
        }
    }

    private void refresh(XBotProfile profile) {
        if (profile.process() != null && !profile.process().isAlive() && profile.state() != XBotProfile.State.OFFLINE) {
            profile.setState(XBotProfile.State.OFFLINE);
            profile.setLastMessage("进程已退出");
        }
    }

    private XBotProfile get(String name) {
        return bots.get(normalize(name));
    }

    private static JsonObject object(String action) {
        JsonObject json = new JsonObject();
        json.addProperty("action", action);
        return json;
    }

    private static String missing(String name) {
        return "§c没有这个 xbot: §f" + name + " §7先输入 /xbot launch " + name;
    }

    private static String normalize(String name) {
        return name.toLowerCase(Locale.ROOT);
    }
}

package com.mcclient;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.concurrent.ConcurrentLinkedQueue;

public class BotProfile {
    public enum State {
        CREATED("已创建"),
        CONNECTING("连接中"),
        ONLINE("在线"),
        OFFLINE("离线"),
        FAILED("失败");

        private final String displayName;

        State(String displayName) {
            this.displayName = displayName;
        }

        public String displayName() {
            return displayName;
        }
    }

    private final String name;
    private State state = State.CREATED;
    private BotConnection connection;
    private BotTask task = BotTask.idle();
    private String lastMessage = "未登录";
    private double x;
    private double y;
    private double z;
    private float yaw;
    private float pitch;
    private float health = 20.0f;
    private int selectedSlot;
    private long lastTaskTick;
    private long lastMessageAt;
    private boolean showLogs;
    private int inventoryWindowId = -1;
    private int inventoryWindowType = -1;
    private int inventoryStateId;
    private final List<BotInventorySlot> hotbarSlots = new ArrayList<>();
    private final List<BotInventorySlot> inventorySlots = new ArrayList<>();
    private final List<BotInventorySlot> containerSlots = new ArrayList<>();
    private String rawWindowItemsHex = "";
    private final Map<Integer, String> rawSlotUpdates = new HashMap<>();
    private final Queue<String> notifications = new ConcurrentLinkedQueue<>();

    public BotProfile(String name) {
        this.name = name;
    }

    public void tick() {
        if (connection != null) {
            connection.tick();
        }
    }

    public String name() {
        return name;
    }

    public State state() {
        return state;
    }

    public void setState(State state) {
        this.state = state;
    }

    public BotConnection connection() {
        return connection;
    }

    public void setConnection(BotConnection connection) {
        this.connection = connection;
    }

    public BotTask task() {
        return task;
    }

    public void setTask(BotTask task) {
        this.task = task;
        this.lastTaskTick = System.currentTimeMillis();
    }

    public String lastMessage() {
        return lastMessage;
    }

    public void setLastMessage(String lastMessage) {
        this.lastMessage = lastMessage;
        this.lastMessageAt = System.currentTimeMillis();
    }

    public void announce(String message) {
        this.lastMessage = message;
        this.notifications.add(message);
    }

    public String consumeNotification() {
        return notifications.poll();
    }

    public double x() {
        return x;
    }

    public double y() {
        return y;
    }

    public double z() {
        return z;
    }

    public void setPosition(double x, double y, double z) {
        this.x = x;
        this.y = y;
        this.z = z;
    }

    public float yaw() {
        return yaw;
    }

    public float pitch() {
        return pitch;
    }

    public void setRotation(float yaw, float pitch) {
        this.yaw = yaw;
        this.pitch = pitch;
    }

    public float health() {
        return health;
    }

    public void setHealth(float health) {
        this.health = health;
    }

    public int selectedSlot() {
        return selectedSlot;
    }

    public void setSelectedSlot(int selectedSlot) {
        this.selectedSlot = Math.max(0, Math.min(8, selectedSlot));
    }

    public long lastTaskTick() {
        return lastTaskTick;
    }

    public long lastMessageAt() {
        return lastMessageAt;
    }

    public boolean isOnline() {
        return state == State.ONLINE;
    }

    public boolean showLogs() {
        return showLogs;
    }

    public void setShowLogs(boolean showLogs) {
        this.showLogs = showLogs;
    }

    public int inventoryWindowId() {
        return inventoryWindowId;
    }

    public int inventoryWindowType() {
        return inventoryWindowType;
    }

    public int inventoryStateId() {
        return inventoryStateId;
    }

    public boolean hasOpenContainer() {
        return inventoryWindowId > 0;
    }

    public List<BotInventorySlot> hotbarSlots() {
        return Collections.unmodifiableList(hotbarSlots);
    }

    public List<BotInventorySlot> inventorySlots() {
        return Collections.unmodifiableList(inventorySlots);
    }

    public List<BotInventorySlot> containerSlots() {
        return Collections.unmodifiableList(containerSlots);
    }

    public String rawWindowItemsHex() {
        return rawWindowItemsHex;
    }

    public Map<Integer, String> rawSlotUpdates() {
        return Collections.unmodifiableMap(rawSlotUpdates);
    }

    public void updateInventorySnapshot(int windowId, int windowType, int stateId,
                                        List<BotInventorySlot> hotbar,
                                        List<BotInventorySlot> inventory,
                                        List<BotInventorySlot> container,
                                        String rawWindowItemsHex,
                                        Map<Integer, String> rawSlotUpdates) {
        this.inventoryWindowId = windowId;
        this.inventoryWindowType = windowType;
        this.inventoryStateId = stateId;
        replaceSlots(this.hotbarSlots, hotbar);
        replaceSlots(this.inventorySlots, inventory);
        replaceSlots(this.containerSlots, container);
        this.rawWindowItemsHex = rawWindowItemsHex == null ? "" : rawWindowItemsHex;
        this.rawSlotUpdates.clear();
        if (rawSlotUpdates != null) {
            this.rawSlotUpdates.putAll(rawSlotUpdates);
        }
    }

    private void replaceSlots(List<BotInventorySlot> target, List<BotInventorySlot> source) {
        target.clear();
        if (source != null) {
            target.addAll(source);
        }
    }

    public String summary() {
        return String.format("§e%s §7%s §f%.1f %.1f %.1f §7%s",
            name, state.displayName(), x, y, z, task.describe());
    }

    public String detail() {
        return String.format(
            "§e%s §7状态:%s 坐标:%.1f %.1f %.1f 血量:%.1f 槽:%d 任务:%s §8%s",
            name, state.displayName(), x, y, z, health, selectedSlot, task.describe(), lastMessage);
    }
}

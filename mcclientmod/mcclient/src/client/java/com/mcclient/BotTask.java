package com.mcclient;

public class BotTask {
    public enum Type {
        IDLE("空闲"),
        FOLLOW("跟随"),
        FOLLOW_ENTITY("跟随实体"),
        GOTO("前往"),
        COLLECT("拾取"),
        TRANSFER("转移"),
        ANTIAFK("防AFK"),
        CPVP("水晶PvP"),
        PVE("PvE"),
        MANUAL("手动");

        private final String displayName;

        Type(String displayName) {
            this.displayName = displayName;
        }

        public String displayName() {
            return displayName;
        }
    }

    private final Type type;
    private final String targetName;
    private final Double x;
    private final Double y;
    private final Double z;
    private final double radius;

    private BotTask(Type type, String targetName, Double x, Double y, Double z, double radius) {
        this.type = type;
        this.targetName = targetName;
        this.x = x;
        this.y = y;
        this.z = z;
        this.radius = radius;
    }

    public static BotTask idle() {
        return new BotTask(Type.IDLE, null, null, null, null, 0.0);
    }

    public static BotTask follow(String targetName) {
        return new BotTask(Type.FOLLOW, targetName, null, null, null, 0.0);
    }

    public static BotTask followEntity(int entityId) {
        return new BotTask(Type.FOLLOW_ENTITY, Integer.toString(entityId), null, null, null, 0.0);
    }

    public static BotTask goTo(double x, double y, double z) {
        return new BotTask(Type.GOTO, null, x, y, z, 0.0);
    }

    public static BotTask collect(double radius) {
        return new BotTask(Type.COLLECT, null, null, null, null, radius);
    }

    public static BotTask transfer() {
        return new BotTask(Type.TRANSFER, null, null, null, null, 0.0);
    }

    public static BotTask antiAfk() {
        return new BotTask(Type.ANTIAFK, null, null, null, null, 0.0);
    }

    public static BotTask cpvp(String ignoreList) {
        return new BotTask(Type.CPVP, ignoreList == null || ignoreList.isBlank() ? null : ignoreList, null, null, null, 0.0);
    }

    public static BotTask pve(String ignoreList) {
        return new BotTask(Type.PVE, ignoreList == null || ignoreList.isBlank() ? null : ignoreList, null, null, null, 0.0);
    }

    public static BotTask manual() {
        return new BotTask(Type.MANUAL, null, null, null, null, 0.0);
    }

    public Type type() {
        return type;
    }

    public String targetName() {
        return targetName;
    }

    public Double x() {
        return x;
    }

    public Double y() {
        return y;
    }

    public Double z() {
        return z;
    }

    public double radius() {
        return radius;
    }

    public String describe() {
        return switch (type) {
            case IDLE -> "空闲";
            case FOLLOW -> "跟随 " + (targetName == null ? "主玩家" : targetName);
            case FOLLOW_ENTITY -> "跟随实体 " + targetName;
            case GOTO -> String.format("前往 %.1f %.1f %.1f", x, y, z);
            case COLLECT -> String.format("拾取 %.1f格", radius);
            case TRANSFER -> "转移物品";
            case ANTIAFK -> "防AFK";
            case CPVP -> targetName == null ? "水晶PvP" : "水晶PvP 忽略 " + targetName;
            case PVE -> targetName == null ? "PvE" : "PvE 忽略 " + targetName;
            case MANUAL -> "手动控制";
        };
    }
}

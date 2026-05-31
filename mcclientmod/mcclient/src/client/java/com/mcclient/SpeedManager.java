package com.mcclient;

import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.phys.Vec3;

public class SpeedManager {
    private static SpeedManager instance;

    public enum SpeedMode {
        ATTRIBUTE("属性修改"),
        DIRECT("直接速度"),
        STRAFE("2b2t");

        private final String displayName;

        SpeedMode(String name) {
            this.displayName = name;
        }

        public String getDisplayName() {
            return displayName;
        }

        public SpeedMode next() {
            SpeedMode[] values = values();
            return values[(this.ordinal() + 1) % values.length];
        }
    }

    private static final double MIN_SPEED = 0.5;
    private static final double MAX_SPEED = 20.0;
    private static final double MIN_STRAFE = 1.0;
    private static final double MAX_STRAFE = 1.3;
    private static final double MIN_TIMER = 1.0;
    private static final double MAX_TIMER = 1.10;

    private double speedMultiplier = 1.0;
    private boolean enabled = false;
    private SpeedMode mode = SpeedMode.ATTRIBUTE;

    private double timerSpeed = 1.04;
    private boolean timerEnabled = true;
    private boolean strafeEnabled = false;
    private double strafeSpeed = 1.0;
    private boolean bhopEnabled = true;
    private boolean directFlyEnabled = false;
    private boolean directDownFlyEnabled = false;

    private SpeedManager() {}

    public static SpeedManager getInstance() {
        if (instance == null) {
            instance = new SpeedManager();
        }
        return instance;
    }

    // --- Timer ---

    public double getTimerSpeed() {
        return timerSpeed;
    }

    public void setTimerSpeed(double value) {
        this.timerSpeed = Math.max(MIN_TIMER, Math.min(MAX_TIMER, value));
    }

    public boolean isTimerEnabled() {
        return timerEnabled;
    }

    public void toggleTimer() {
        this.timerEnabled = !timerEnabled;
        Mcclient.LOGGER.info("Timer: {}", timerEnabled ? "开启" : "关闭");
    }

    public boolean isTimerActive() {
        return enabled && mode == SpeedMode.STRAFE && timerEnabled && timerSpeed > 1.0;
    }

    // --- Strafe (velocity multiplier) ---

    public boolean isStrafeEnabled() {
        return strafeEnabled;
    }

    public void toggleStrafe() {
        this.strafeEnabled = !strafeEnabled;
        Mcclient.LOGGER.info("Strafe: {}", strafeEnabled ? "开启" : "关闭");
    }

    public boolean isStrafeActive() {
        return enabled && mode == SpeedMode.STRAFE && strafeEnabled;
    }

    // --- Common ---

    public void setSpeedMultiplier(double value) {
        this.speedMultiplier = Math.max(MIN_SPEED, Math.min(MAX_SPEED, value));
    }

    public double getSpeedMultiplier() {
        return enabled ? speedMultiplier : 1.0;
    }

    public double getRawSpeedMultiplier() {
        return speedMultiplier;
    }

    public boolean isEnabled() {
        return enabled;
    }

    public void toggleEnabled() {
        enabled = !enabled;
        Mcclient.LOGGER.info("速度控制 {}", enabled ? "启用" : "禁用");
    }

    public SpeedMode getMode() {
        return mode;
    }

    public void cycleMode() {
        mode = mode.next();
        Mcclient.LOGGER.info("速度模式: {}", mode.getDisplayName());
    }

    public void setMode(SpeedMode mode) {
        this.mode = mode;
    }

    public double getStrafeSpeed() {
        return strafeSpeed;
    }

    public void setStrafeSpeed(double value) {
        this.strafeSpeed = Math.max(MIN_STRAFE, Math.min(MAX_STRAFE, value));
    }

    public boolean isBhopEnabled() {
        return bhopEnabled;
    }

    public void toggleBhop() {
        this.bhopEnabled = !bhopEnabled;
    }

    public boolean isDirectFlyEnabled() {
        return directFlyEnabled;
    }

    public void toggleDirectFly() {
        directFlyEnabled = !directFlyEnabled;
        Mcclient.LOGGER.info("直接速度上飞 {}", directFlyEnabled ? "开启" : "关闭");
    }

    public boolean isDirectDownFlyEnabled() {
        return directDownFlyEnabled;
    }

    public void toggleDirectDownFly() {
        directDownFlyEnabled = !directDownFlyEnabled;
        Mcclient.LOGGER.info("直接速度下飞 {}", directDownFlyEnabled ? "开启" : "关闭");
    }

    public double getDirectFlyVelocity() {
        return Math.max(0.42, Math.min(3.0, 0.28 * speedMultiplier));
    }

    public void reset() {
        speedMultiplier = 1.0;
        mode = SpeedMode.ATTRIBUTE;
        timerSpeed = 1.04;
        timerEnabled = true;
        strafeEnabled = false;
        strafeSpeed = 1.0;
        bhopEnabled = true;
        directFlyEnabled = false;
        directDownFlyEnabled = false;
        Mcclient.LOGGER.info("速度重置到正常值");
    }

    public String getFormattedSpeed() {
        if (mode == SpeedMode.STRAFE) {
            StringBuilder sb = new StringBuilder();
            if (timerEnabled) sb.append(String.format("T%.2f", timerSpeed));
            if (strafeEnabled) {
                if (!sb.isEmpty()) sb.append("+");
                sb.append(String.format("S%.2fx", strafeSpeed));
            }
            if (sb.isEmpty()) sb.append("BHop");
            return sb.toString();
        }
        return String.format("%.1fx", speedMultiplier);
    }

    public String getModeShort() {
        return switch (mode) {
            case ATTRIBUTE -> "属性";
            case DIRECT -> "直接";
            case STRAFE -> "2b2t";
        };
    }

    public static double getMinStrafe() { return MIN_STRAFE; }
    public static double getMaxStrafe() { return MAX_STRAFE; }
    public static double getMinTimer() { return MIN_TIMER; }
    public static double getMaxTimer() { return MAX_TIMER; }
}

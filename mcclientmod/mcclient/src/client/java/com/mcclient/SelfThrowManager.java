package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.util.Mth;
import net.minecraft.world.phys.Vec3;

public class SelfThrowManager {
    private static SelfThrowManager instance;

    private boolean enabled = false;
    private boolean active = false;
    private double launchPower = 1.8;
    private double gravityScale = 1.0;
    private double bounceRetention = 0.72;
    private double airDrag = 0.985;
    private int maxActiveTicks = 45;
    private boolean autoBounce = true;
    private boolean preserveAimDirection = true;

    private Vec3 velocity = Vec3.ZERO;
    private int activeTicks = 0;
    private String statusText = "待机";

    private static final double MIN_POWER = 0.6;
    private static final double MAX_POWER = 4.0;
    private static final double MIN_GRAVITY = 0.2;
    private static final double MAX_GRAVITY = 3.0;
    private static final double MIN_BOUNCE = 0.0;
    private static final double MAX_BOUNCE = 0.95;
    private static final double MIN_DRAG = 0.85;
    private static final double MAX_DRAG = 0.999;
    private static final int MIN_TICKS = 10;
    private static final int MAX_TICKS = 200;

    private SelfThrowManager() {}

    public static SelfThrowManager getInstance() {
        if (instance == null) {
            instance = new SelfThrowManager();
        }
        return instance;
    }

    public void tick() {
        if (!enabled) {
            statusText = "关闭";
            return;
        }

        Minecraft client = Minecraft.getInstance();
        LocalPlayer player = client.player;
        if (player == null) {
            statusText = "无玩家";
            return;
        }

        if (active) {
            if (isBlocked(player)) {
                stop("环境阻止");
            } else if (activeTicks <= 0) {
                stop("结束");
            } else {
                statusText = String.format("飞行中 %.2f", velocity.length());
            }
        } else {
            statusText = "待机";
        }
    }

    public void launch() {
        Minecraft client = Minecraft.getInstance();
        LocalPlayer player = client.player;
        if (player == null) return;

        if (!enabled) {
            enabled = true;
        }

        if (isBlocked(player)) {
            statusText = "环境阻止";
            return;
        }

        Vec3 direction;
        if (preserveAimDirection) {
            direction = player.getViewVector(1.0f);
        } else {
            Vec3 move = new Vec3(player.getX() - player.xOld, 0.0, player.getZ() - player.zOld);
            direction = move.lengthSqr() > 1.0E-4 ? move.normalize() : player.getViewVector(1.0f);
        }

        if (direction.lengthSqr() < 1.0E-6) {
            direction = new Vec3(0.0, 1.0, 0.0);
        }

        Vec3 normalized = direction.normalize();
        Vec3 base = normalized.scale(launchPower);

        // Give it a slightly spherical arc feel instead of a flat dash.
        double upward = Math.max(0.22, Math.abs(normalized.y) * launchPower + 0.18);
        velocity = new Vec3(base.x, upward, base.z);
        active = true;
        activeTicks = maxActiveTicks;
        statusText = "已发射";

        player.setDeltaMovement(velocity);
        player.hurtMarked = true;
    }

    public void applyPhysics(LocalPlayer player) {
        if (!enabled || !active) return;

        if (isBlocked(player)) {
            stop("环境阻止");
            return;
        }

        activeTicks--;

        Vec3 current = velocity;

        if (autoBounce) {
            if (player.horizontalCollision) {
                current = new Vec3(-current.x * bounceRetention, current.y, -current.z * bounceRetention);
                statusText = "墙面反弹";
            }
            if ((player.onGround() || player.verticalCollision) && current.y < 0.0) {
                double bouncedY = -current.y * bounceRetention;
                if (bouncedY < 0.08) {
                    bouncedY = 0.0;
                }
                current = new Vec3(current.x * bounceRetention, bouncedY, current.z * bounceRetention);
                statusText = bouncedY > 0.0 ? "地面反弹" : "滚停";
            }
        }

        current = new Vec3(
            current.x * airDrag,
            (current.y - 0.08 * gravityScale) * Math.min(0.999, airDrag + 0.004),
            current.z * airDrag
        );

        velocity = current;
        player.setDeltaMovement(current);
        player.hurtMarked = true;

        if ((player.onGround() && current.lengthSqr() < 0.02 * 0.02) || current.lengthSqr() < 0.01 * 0.01) {
            stop("结束");
        }
    }

    private boolean isBlocked(LocalPlayer player) {
        return player.isInWater()
            || player.isInLava()
            || player.isFallFlying()
            || player.getVehicle() != null
            || FreecamManager.getInstance().isEnabled();
    }

    private void stop(String reason) {
        active = false;
        activeTicks = 0;
        velocity = Vec3.ZERO;
        statusText = reason;
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() {
        setEnabled(!enabled);
    }

    public void setEnabled(boolean enabled) {
        if (this.enabled == enabled) return;
        this.enabled = enabled;
        if (!enabled) {
            stop("关闭");
        } else {
            statusText = "待机";
        }
        Mcclient.LOGGER.info("自投掷 {}", enabled ? "启用" : "禁用");
    }

    public boolean isActive() { return active; }
    public String getStatusText() { return statusText; }

    public double getLaunchPower() { return launchPower; }
    public void setLaunchPower(double value) { launchPower = Mth.clamp(value, MIN_POWER, MAX_POWER); }

    public double getGravityScale() { return gravityScale; }
    public void setGravityScale(double value) { gravityScale = Mth.clamp(value, MIN_GRAVITY, MAX_GRAVITY); }

    public double getBounceRetention() { return bounceRetention; }
    public void setBounceRetention(double value) { bounceRetention = Mth.clamp(value, MIN_BOUNCE, MAX_BOUNCE); }

    public double getAirDrag() { return airDrag; }
    public void setAirDrag(double value) { airDrag = Mth.clamp(value, MIN_DRAG, MAX_DRAG); }

    public int getMaxActiveTicks() { return maxActiveTicks; }
    public void setMaxActiveTicks(int value) { maxActiveTicks = Mth.clamp(value, MIN_TICKS, MAX_TICKS); }

    public boolean isAutoBounce() { return autoBounce; }
    public void toggleAutoBounce() { autoBounce = !autoBounce; }

    public boolean isPreserveAimDirection() { return preserveAimDirection; }
    public void togglePreserveAimDirection() { preserveAimDirection = !preserveAimDirection; }

    public void reset() {
        launchPower = 1.8;
        gravityScale = 1.0;
        bounceRetention = 0.72;
        airDrag = 0.985;
        maxActiveTicks = 45;
        autoBounce = true;
        preserveAimDirection = true;
        if (!active) {
            statusText = enabled ? "待机" : "关闭";
        }
    }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";
        String mode = active ? "§a" : "§e";
        return String.format("%sP%.1f G%.1f B%.0f%% D%.3f T%d §7%s",
            mode, launchPower, gravityScale, bounceRetention * 100.0, airDrag, maxActiveTicks, statusText);
    }

    public static double getMinPower() { return MIN_POWER; }
    public static double getMaxPower() { return MAX_POWER; }
    public static double getMinGravity() { return MIN_GRAVITY; }
    public static double getMaxGravity() { return MAX_GRAVITY; }
    public static double getMinBounce() { return MIN_BOUNCE; }
    public static double getMaxBounce() { return MAX_BOUNCE; }
    public static double getMinDrag() { return MIN_DRAG; }
    public static double getMaxDrag() { return MAX_DRAG; }
    public static int getMinTicks() { return MIN_TICKS; }
    public static int getMaxTicks() { return MAX_TICKS; }
}

package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.util.Mth;

public class FreecamManager {
    private static FreecamManager instance;

    private boolean enabled = false;

    private double camX, camY, camZ;
    private double prevCamX, prevCamY, prevCamZ;
    private float camYaw, camPitch;
    private float prevCamYaw, prevCamPitch;

    private float savedPlayerYaw, savedPlayerPitch;
    private float savedPlayerYawO, savedPlayerPitchO;
    private float savedHeadYaw;
    private double speed = 1.0;

    public static FreecamManager getInstance() {
        if (instance == null) instance = new FreecamManager();
        return instance;
    }

    public void toggle() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null) return;

        if (!enabled) {
            LocalPlayer player = mc.player;
            camX = prevCamX = player.getX();
            camY = prevCamY = player.getEyeY();
            camZ = prevCamZ = player.getZ();
            camYaw = prevCamYaw = player.getYRot();
            camPitch = prevCamPitch = player.getXRot();
            savedPlayerYaw = player.getYRot();
            savedPlayerPitch = player.getXRot();
            savedPlayerYawO = player.yRotO;
            savedPlayerPitchO = player.xRotO;
            savedHeadYaw = player.yHeadRot;
            enabled = true;
            Mcclient.LOGGER.info("灵魂出窍 启用");
        } else {
            enabled = false;
            Mcclient.LOGGER.info("灵魂出窍 禁用");
        }
    }

    public void tick() {
        if (!enabled) return;
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null) {
            enabled = false;
            return;
        }

        LocalPlayer player = mc.player;

        // Capture mouse rotation deltas from the player (Minecraft updates these from mouse)
        float deltaYaw = player.getYRot() - savedPlayerYaw;
        float deltaPitch = player.getXRot() - savedPlayerPitch;

        // Save previous frame for interpolation
        prevCamX = camX;
        prevCamY = camY;
        prevCamZ = camZ;
        prevCamYaw = camYaw;
        prevCamPitch = camPitch;

        camYaw += deltaYaw;
        camPitch = Math.max(-90.0f, Math.min(90.0f, camPitch + deltaPitch));

        // Reset player rotation so the body doesn't turn
        player.setYRot(savedPlayerYaw);
        player.setXRot(savedPlayerPitch);
        player.yRotO = savedPlayerYawO;
        player.xRotO = savedPlayerPitchO;
        player.setYHeadRot(savedHeadYaw);

        // Process camera movement from keyboard
        var options = mc.options;
        double forward = 0, strafe = 0, vertical = 0;
        if (options.keyUp.isDown()) forward += 1;
        if (options.keyDown.isDown()) forward -= 1;
        if (options.keyLeft.isDown()) strafe += 1;
        if (options.keyRight.isDown()) strafe -= 1;
        if (options.keyJump.isDown()) vertical += 1;
        if (options.keyShift.isDown()) vertical -= 1;

        double effectiveSpeed = options.keySprint.isDown() ? speed * 3.0 : speed;

        double yawRad = Math.toRadians(camYaw);
        double pitchRad = Math.toRadians(camPitch);
        double cosPitch = Math.cos(pitchRad);
        double sinPitch = Math.sin(pitchRad);
        double sinYaw = Math.sin(yawRad);
        double cosYaw = Math.cos(yawRad);

        // Forward vector follows both yaw and pitch (spectator-like flying)
        double fwdX = -sinYaw * cosPitch;
        double fwdY = -sinPitch;
        double fwdZ = cosYaw * cosPitch;

        // Strafe is purely horizontal
        double strX = cosYaw;
        double strZ = sinYaw;

        camX += (forward * fwdX + strafe * strX) * effectiveSpeed;
        camY += (forward * fwdY + vertical) * effectiveSpeed;
        camZ += (forward * fwdZ + strafe * strZ) * effectiveSpeed;
    }

    public boolean isEnabled() { return enabled; }

    public double getInterpolatedX(float partialTick) {
        return Mth.lerp(partialTick, prevCamX, camX);
    }

    public double getInterpolatedY(float partialTick) {
        return Mth.lerp(partialTick, prevCamY, camY);
    }

    public double getInterpolatedZ(float partialTick) {
        return Mth.lerp(partialTick, prevCamZ, camZ);
    }

    public float getInterpolatedYaw(float partialTick) {
        return Mth.lerp(partialTick, prevCamYaw, camYaw);
    }

    public float getInterpolatedPitch(float partialTick) {
        return Mth.lerp(partialTick, prevCamPitch, camPitch);
    }

    public double getSpeed() { return speed; }
    public void setSpeed(double speed) { this.speed = Math.max(0.1, Math.min(10.0, speed)); }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";
        return String.format("速%.1f (%.0f, %.0f, %.0f)", speed, camX, camY, camZ);
    }
}

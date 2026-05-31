package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.item.AxeItem;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.CrossbowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.ProjectileWeaponItem;
import net.minecraft.world.item.TridentItem;
import net.minecraft.world.phys.Vec3;

public class AimAssistManager {
    private static AimAssistManager instance;

    private boolean enabled = false;
    private double range = 6.0;
    private double fov = 60.0;
    private double smoothness = 0.3;
    private boolean hostileOnly = true;
    private boolean aimEnabled = true;
    private boolean autoAttack = false;

    private LivingEntity currentTarget = null;
    private String statusText = "待机";

    private static final double MIN_RANGE = 3.0;
    private static final double MAX_RANGE = 20.0;
    private static final double MIN_FOV = 15.0;
    private static final double MAX_FOV = 180.0;
    private static final double MIN_SMOOTH = 0.05;
    private static final double MAX_SMOOTH = 1.0;
    private static final double MELEE_REACH = 3.5;

    private AimAssistManager() {}

    public static AimAssistManager getInstance() {
        if (instance == null) {
            instance = new AimAssistManager();
        }
        return instance;
    }

    public void tick() {
        if (!enabled) return;

        Minecraft client = Minecraft.getInstance();
        LocalPlayer player = client.player;
        if (player == null || client.screen != null) {
            currentTarget = null;
            statusText = "界面中";
            return;
        }
        if (!isHoldingWeapon(player)) {
            currentTarget = null;
            statusText = "需武器";
            return;
        }

        LivingEntity target = findBestTarget(player);
        currentTarget = target;
        if (target == null) {
            statusText = "无目标";
            return;
        }

        if (aimEnabled) {
            aimAt(player, target);
        }
        statusText = aimEnabled ? "对准目标" : "仅锁定";

        if (autoAttack) {
            tryAttack(client, player, target);
        }
    }

    private LivingEntity findBestTarget(LocalPlayer player) {
        ClientLevel level = Minecraft.getInstance().level;
        if (level == null) return null;

        Vec3 eyePos = player.getEyePosition(1.0f);
        Vec3 lookVec = player.getViewVector(1.0f);
        Vec3 playerVel = new Vec3(
            player.getX() - player.xOld,
            player.getY() - player.yOld,
            player.getZ() - player.zOld
        );

        LivingEntity bestTarget = null;
        double bestScore = Double.MAX_VALUE;

        for (LivingEntity entity : level.getEntitiesOfClass(
                LivingEntity.class, player.getBoundingBox().inflate(range, range, range))) {
            if (entity == player || !entity.isAlive() || entity.isRemoved()) continue;
            if (hostileOnly && !(entity instanceof Enemy)) continue;

            Vec3 entityCenter = entity.position().add(0, entity.getBbHeight() * 0.55, 0);
            double distance = eyePos.distanceTo(entityCenter);
            if (distance > range || distance < 0.5) continue;

            Vec3 entityVel = new Vec3(
                entity.getX() - entity.xOld,
                entity.getY() - entity.yOld,
                entity.getZ() - entity.zOld
            );
            Vec3 relVel = entityVel.subtract(playerVel);
            double predFactor = distance < 2.5 ? 0.5 : (distance < 4.0 ? 0.9 : 1.4);
            Vec3 predicted = entityCenter.add(relVel.scale(predFactor));

            Vec3 toEntity = predicted.subtract(eyePos);
            Vec3 toEntityNorm = toEntity.normalize();
            double dot = lookVec.dot(toEntityNorm);
            double angle = Math.toDegrees(Math.acos(Mth.clamp(dot, -1.0, 1.0)));
            if (angle > fov / 2.0) continue;

            double score = angle * 0.75 + distance * 0.25;
            if (score < bestScore) {
                bestScore = score;
                bestTarget = entity;
            }
        }

        return bestTarget;
    }

    private void aimAt(LocalPlayer player, LivingEntity target) {
        Vec3 eyePos = player.getEyePosition(1.0f);

        Vec3 targetVel = new Vec3(
            target.getX() - target.xOld,
            target.getY() - target.yOld,
            target.getZ() - target.zOld
        );
        Vec3 playerVel = new Vec3(
            player.getX() - player.xOld,
            player.getY() - player.yOld,
            player.getZ() - player.zOld
        );
        Vec3 relativeVel = targetVel.subtract(playerVel);

        Vec3 targetCenter = target.position().add(0, target.getBbHeight() * 0.55, 0);
        double distance = eyePos.distanceTo(targetCenter);
        double predictionTicks = distance < 2.5 ? 0.35 : (distance < 4.0 ? 0.75 : 1.1);
        Vec3 predictedPos = targetCenter.add(relativeVel.scale(predictionTicks));

        double dx = predictedPos.x - eyePos.x;
        double dy = predictedPos.y - eyePos.y;
        double dz = predictedPos.z - eyePos.z;
        double horizontalDist = Math.sqrt(dx * dx + dz * dz);

        float targetYaw = (float) (Math.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0F;
        float targetPitch = (float) (-(Math.atan2(dy, horizontalDist) * (180.0 / Math.PI)));

        float yawDiff = Mth.wrapDegrees(targetYaw - player.getYRot());
        float pitchDiff = targetPitch - player.getXRot();

        double adaptiveSmooth = smoothness;
        double distanceBoost = distance < MELEE_REACH ? 2.6 : 1.8;
        adaptiveSmooth = Math.min(1.0, adaptiveSmooth * distanceBoost);

        float newYaw = player.getYRot() + yawDiff * (float) adaptiveSmooth;
        float newPitch = Mth.clamp(player.getXRot() + pitchDiff * (float) adaptiveSmooth, -90.0F, 90.0F);

        player.yRotO = player.getYRot();
        player.xRotO = player.getXRot();
        player.setYRot(newYaw);
        player.setXRot(newPitch);
    }

    private void tryAttack(Minecraft client, LocalPlayer player, LivingEntity target) {
        if (client.gameMode == null) return;
        if (player.getAttackStrengthScale(0.5f) < 0.9f) return;

        Vec3 eyePos = player.getEyePosition(1.0f);
        Vec3 targetCenter = target.position().add(0, target.getBbHeight() / 2.0, 0);
        double distance = eyePos.distanceTo(targetCenter);

        if (distance > MELEE_REACH) return;

        Vec3 lookVec = player.getViewVector(1.0f);
        Vec3 toTarget = targetCenter.subtract(eyePos).normalize();
        double dot = lookVec.dot(toTarget);
        double angle = Math.toDegrees(Math.acos(Mth.clamp(dot, -1.0, 1.0)));

        double hitboxSize = Math.max(target.getBbWidth(), target.getBbHeight()) / 2.0;
        double hitboxAngle = Math.toDegrees(Math.atan2(hitboxSize + 0.3, distance));
        double maxAngle = Math.max(hitboxAngle, 10.0);

        if (angle <= maxAngle) {
            client.gameMode.attack(player, target);
            player.swing(InteractionHand.MAIN_HAND);
            statusText = "自动攻击";
        }
    }

    private boolean isHoldingWeapon(LocalPlayer player) {
        ItemStack stack = player.getMainHandItem();
        if (stack.isEmpty()) return false;
        Item item = stack.getItem();
        return isSword(item)
            || item instanceof AxeItem
            || item instanceof TridentItem
            || item instanceof BowItem
            || item instanceof CrossbowItem
            || item instanceof ProjectileWeaponItem
            || item == Items.MACE;
    }

    private boolean isSword(Item item) {
        return item == Items.WOODEN_SWORD
            || item == Items.STONE_SWORD
            || item == Items.IRON_SWORD
            || item == Items.GOLDEN_SWORD
            || item == Items.DIAMOND_SWORD
            || item == Items.NETHERITE_SWORD;
    }

    // --- Getters / Setters ---

    public boolean isEnabled() { return enabled; }
    public void toggleEnabled() {
        enabled = !enabled;
        if (!enabled) currentTarget = null;
        Mcclient.LOGGER.info("瞄准辅助 {}", enabled ? "启用" : "禁用");
    }

    public double getRange() { return range; }
    public void setRange(double value) {
        this.range = Mth.clamp(value, MIN_RANGE, MAX_RANGE);
    }

    public double getFov() { return fov; }
    public void setFov(double value) {
        this.fov = Mth.clamp(value, MIN_FOV, MAX_FOV);
    }

    public double getSmoothness() { return smoothness; }
    public void setSmoothness(double value) {
        this.smoothness = Mth.clamp(value, MIN_SMOOTH, MAX_SMOOTH);
    }

    public boolean isHostileOnly() { return hostileOnly; }
    public void toggleHostileOnly() {
        hostileOnly = !hostileOnly;
        Mcclient.LOGGER.info("瞄准目标: {}", hostileOnly ? "仅敌对" : "所有生物");
    }

    public boolean isAimEnabled() { return aimEnabled; }
    public void toggleAimEnabled() {
        aimEnabled = !aimEnabled;
        Mcclient.LOGGER.info("自动对准 {}", aimEnabled ? "启用" : "禁用");
    }

    public boolean isAutoAttack() { return autoAttack; }
    public void toggleAutoAttack() {
        autoAttack = !autoAttack;
        Mcclient.LOGGER.info("自动攻击 {}", autoAttack ? "启用" : "禁用");
    }

    public LivingEntity getCurrentTarget() { return currentTarget; }

    public void reset() {
        range = 6.0;
        fov = 60.0;
        smoothness = 0.3;
        hostileOnly = true;
        aimEnabled = true;
        autoAttack = false;
        currentTarget = null;
        statusText = enabled ? "待机" : "关闭";
        Mcclient.LOGGER.info("瞄准辅助设置已重置");
    }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";
        String base = String.format("R%.0f F%.0f S%.0f%%", range, fov, smoothness * 100);
        if (aimEnabled) base += " §b准";
        if (autoAttack) base += " §c⚔";
        if (currentTarget != null) base += " §e" + currentTarget.getName().getString();
        else if (!"待机".equals(statusText)) base += " §7" + statusText;
        return base;
    }

    public static double getMinRange() { return MIN_RANGE; }
    public static double getMaxRange() { return MAX_RANGE; }
    public static double getMinFov() { return MIN_FOV; }
    public static double getMaxFov() { return MAX_FOV; }
    public static double getMinSmooth() { return MIN_SMOOTH; }
    public static double getMaxSmooth() { return MAX_SMOOTH; }
}

package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.protocol.game.ServerboundMovePlayerPacket;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.Vec3;

public class MacePvpManager {
    private static MacePvpManager instance;

    private boolean enabled = false;
    private double range = 5.5;
    private double fov = 120.0;
    private double smoothness = 0.35;
    private double minFallDistance = 1.8;
    private boolean fallbackNormalHit = true;
    private boolean attackEntities = false;
    private boolean leftClickTeleportSmash = false;
    private boolean accumulationMode = false;
    private double teleportSmashHeight = 4.0;
    private double teleportSmashSpeed = 2.6;

    private LivingEntity currentTarget = null;
    private LivingEntity pendingLeftSmashTarget = null;
    private int restoreSlot = -1;
    private int restoreTicks = 0;
    private int lastAttackTick = -9999;
    private boolean attackKeyWasDown = false;
    private boolean leftSmashActive = false;
    private boolean leftSmashDescending = false;
    private boolean accumulationFloatActive = false;
    private boolean accumulationDivePending = false;
    private double leftSmashX = 0.0;
    private double leftSmashZ = 0.0;
    private double leftSmashBaseY = 0.0;
    private double leftSmashTopY = 0.0;
    private double accumulationBaseY = 0.0;
    private int leftSmashSwordSlot = -1;
    private int leftSmashMaceSlot = -1;
    private boolean leftSmashHadSwordCadence = false;
    private String statusText = "待机";

    private static final double MIN_RANGE = 3.0;
    private static final double MAX_RANGE = 8.0;
    private static final double MIN_FOV = 20.0;
    private static final double MAX_FOV = 180.0;
    private static final double MIN_SMOOTH = 0.05;
    private static final double MAX_SMOOTH = 1.0;
    private static final double MIN_FALL = 1.5;
    private static final double MAX_FALL = 10.0;
    private static final double MIN_TELEPORT_HEIGHT = 2.0;
    private static final double MAX_TELEPORT_HEIGHT = 128.0;
    private static final double MIN_TELEPORT_SPEED = 0.01;
    private static final double MAX_TELEPORT_SPEED = 12.0;
    private static final double MELEE_REACH = 3.6;
    private static final double TARGET_BUFFER = 0.2;
    private static final float READY_THRESHOLD = 0.999f;
    private static final double TELEPORT_BATCH_HEIGHT = 10.0;
    private static final double ACCUMULATION_RISE_STEP = 0.22;
    private static final double ACCUMULATION_MAX_HEIGHT = 32.0;
    private static final double ACCUMULATION_DIVE_SPEED = 3.2;
    private static final int LEFT_SMASH_MAX_PACKETS_PER_TICK = 16;

    private MacePvpManager() {}

    public static MacePvpManager getInstance() {
        if (instance == null) {
            instance = new MacePvpManager();
        }
        return instance;
    }

    public void tick() {
        Minecraft client = Minecraft.getInstance();
        if (!enabled) {
            attackKeyWasDown = client.options.keyAttack.isDown();
            return;
        }

        LocalPlayer player = client.player;
        if (player == null || client.screen != null) {
            attackKeyWasDown = client.options.keyAttack.isDown();
            stopLeftSmash();
            stopAccumulationFloat();
            currentTarget = null;
            statusText = "界面中";
            return;
        }

        tickRestoreSlot(player);
        if (leftSmashActive) {
            processLeftSmash(client, player);
            return;
        }

        int swordSlot = findBestSwordSlot(player);
        int maceSlot = findBestMaceSlot(player);
        if (maceSlot == -1) {
            attackKeyWasDown = client.options.keyAttack.isDown();
            stopLeftSmash();
            stopAccumulationFloat();
            currentTarget = null;
            statusText = "缺重锤";
            return;
        }

        int selectedSlot = player.getInventory().getSelectedSlot();
        boolean holdingMace = selectedSlot == maceSlot;
        boolean hasSwordCadence = swordSlot >= 0 && swordSlot != maceSlot && selectedSlot == swordSlot;
        if (accumulationMode && (hasSwordCadence || holdingMace)) {
            tickAccumulationFloat(player);
        } else {
            stopAccumulationFloat();
        }

        currentTarget = findBestTarget(player);
        if (currentTarget == null) {
            attackKeyWasDown = client.options.keyAttack.isDown();
            statusText = accumulationFloatActive ? getAccumulationStatus(player) : "无目标";
            return;
        }

        boolean leftClickPressed = consumeAttackPress(client);
        tryAttack(client, player, currentTarget, swordSlot, maceSlot, leftClickPressed);
    }

    private void tickRestoreSlot(LocalPlayer player) {
        if (restoreTicks <= 0) return;
        restoreTicks--;
        if (restoreTicks <= 0 && restoreSlot >= 0 && restoreSlot < 9
                && player.getInventory().getSelectedSlot() != restoreSlot) {
            player.getInventory().setSelectedSlot(restoreSlot);
        }
        if (restoreTicks <= 0) {
            restoreSlot = -1;
        }
    }

    private LivingEntity findBestTarget(LocalPlayer player) {
        double targetRange = range;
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
                LivingEntity.class, player.getBoundingBox().inflate(targetRange, targetRange, targetRange))) {
            if (!isValidTarget(player, entity)) continue;
            Vec3 entityCenter = entity.position().add(0, entity.getBbHeight() * 0.55, 0);
            double distance = eyePos.distanceTo(entityCenter);
            if (distance > targetRange || distance < 0.5) continue;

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

    private boolean isValidTarget(LocalPlayer player, LivingEntity entity) {
        if (entity == player || !entity.isAlive() || entity.isRemoved()) return false;
        if (entity instanceof Player otherPlayer) {
            return !otherPlayer.isSpectator();
        }
        return attackEntities;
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

    private boolean consumeAttackPress(Minecraft client) {
        boolean down = client.options.keyAttack.isDown();
        boolean pressed = down && !attackKeyWasDown;
        attackKeyWasDown = down;
        return pressed;
    }

    private void tryAttack(Minecraft client, LocalPlayer player, LivingEntity target,
                           int swordSlot, int maceSlot, boolean leftClickPressed) {
        if (client.gameMode == null) return;
        if (player.tickCount == lastAttackTick) {
            statusText = "本tick已攻击";
            return;
        }
        int selectedSlot = player.getInventory().getSelectedSlot();
        boolean holdingMace = selectedSlot == maceSlot;
        boolean manualAttackMode = leftClickTeleportSmash;
        boolean manualTeleportRequest = manualAttackMode && leftClickPressed;
        boolean hasSwordCadence = swordSlot >= 0 && swordSlot != maceSlot && selectedSlot == swordSlot;
        if (!hasSwordCadence && !holdingMace) {
            statusText = "需手持剑/锤";
            return;
        }
        if (manualAttackMode && !leftClickPressed) {
            statusText = "等左砸";
            return;
        }
        if (manualTeleportRequest) {
            stopAccumulationFloat();
            if (!isAttackAligned(player, target)) {
                statusText = "对准目标";
                return;
            }
            if (!startLeftSmash(player, target, swordSlot, maceSlot, hasSwordCadence)) {
                statusText = "左砸受阻";
            }
            return;
        }

        float attackStrength = player.getAttackStrengthScale(0.0f);
        if (attackStrength < READY_THRESHOLD) {
            statusText = String.format("等冷却 %.0f%%", attackStrength * 100.0f);
            return;
        }

        boolean aligned = isAttackAligned(player, target);
        boolean smashReady = canAttemptSmash(player);
        if (accumulationMode) {
            double accumulatedHeight = getAccumulatedHeight(player);
            if (accumulationDivePending && smashReady) {
                accumulationDivePending = false;
            } else if (!smashReady && aligned && accumulatedHeight >= minFallDistance) {
                startAccumulationDive(player, accumulatedHeight);
                statusText = String.format("累积下砸 %.1f", accumulatedHeight);
                return;
            }
        }
        if (accumulationMode && !smashReady) {
            statusText = getAccumulationStatus(player);
            return;
        }
        if (!aligned) {
            statusText = "靠近目标";
            return;
        }
        if (!smashReady) {
            if (!fallbackNormalHit) {
                statusText = "等重击";
                return;
            }
        }

        int prevSlot = player.getInventory().getSelectedSlot();
        if (prevSlot != maceSlot) {
            player.getInventory().setSelectedSlot(maceSlot);
        }

        client.gameMode.attack(player, target);
        player.swing(InteractionHand.MAIN_HAND);
        lastAttackTick = player.tickCount;
        statusText = smashReady ? "重锤重击" : "普通重锤";

        int nextSlot = hasSwordCadence ? swordSlot : prevSlot;
        if (nextSlot >= 0 && nextSlot < 9 && nextSlot != maceSlot) {
            restoreSlot = nextSlot;
            restoreTicks = 1;
        }
    }

    private boolean startLeftSmash(LocalPlayer player, LivingEntity target, int swordSlot, int maceSlot, boolean hasSwordCadence) {
        if (player.isInWater()
                || player.isInLava()
                || player.isFallFlying()
                || player.getVehicle() != null
                || player.hasEffect(MobEffects.SLOW_FALLING)) {
            return false;
        }

        leftSmashActive = true;
        leftSmashDescending = false;
        pendingLeftSmashTarget = target;
        leftSmashX = player.getX();
        leftSmashZ = player.getZ();
        leftSmashBaseY = player.getY();
        leftSmashTopY = leftSmashBaseY + teleportSmashHeight;
        leftSmashSwordSlot = swordSlot;
        leftSmashMaceSlot = maceSlot;
        leftSmashHadSwordCadence = hasSwordCadence;

        double verticalDrop = leftSmashTopY - leftSmashBaseY;
        if (verticalDrop < minFallDistance) {
            leftSmashTopY = leftSmashBaseY + minFallDistance + 0.1;
        }
        player.setDeltaMovement(Vec3.ZERO);
        player.hurtMarked = true;
        statusText = "左砸上升";
        return true;
    }

    private void processLeftSmash(Minecraft client, LocalPlayer player) {
        if (!leftSmashActive) return;
        if (pendingLeftSmashTarget == null || !pendingLeftSmashTarget.isAlive() || pendingLeftSmashTarget.isRemoved()) {
            stopLeftSmash();
            statusText = "左砸丢目标";
            return;
        }

        if (!leftSmashDescending) {
            sendLeftSmashBatches(player, leftSmashTopY);
            leftSmashDescending = true;
            double verticalDrop = leftSmashTopY - leftSmashBaseY;
            player.fallDistance = (float) Math.max(player.fallDistance, verticalDrop);
            statusText = "左砸下落";
        }

        sendLeftSmashBatches(player, leftSmashBaseY);
        if (Math.abs(player.getY() - leftSmashBaseY) > 1.0E-3) {
            statusText = "左砸下落";
            return;
        }
        finishLeftSmashAttack(client, player);
    }

    private void sendLeftSmashBatches(LocalPlayer player, double targetY) {
        int sent = 0;
        while (sent < LEFT_SMASH_MAX_PACKETS_PER_TICK) {
            double currentY = player.getY();
            double delta = targetY - currentY;
            if (Math.abs(delta) <= 1.0E-3) {
                return;
            }
            double step = Math.min(Math.abs(delta), TELEPORT_BATCH_HEIGHT);
            double nextY = currentY + Math.copySign(step, delta);
            sendTeleportPosition(player, leftSmashX, nextY, leftSmashZ, false);
            sent++;
        }
        player.setDeltaMovement(Vec3.ZERO);
        player.hurtMarked = true;
    }

    private void tickAccumulationFloat(LocalPlayer player) {
        if (player.isInWater()
                || player.isInLava()
                || player.isFallFlying()
                || player.getVehicle() != null
                || player.hasEffect(MobEffects.SLOW_FALLING)) {
            stopAccumulationFloat();
            return;
        }

        if (!accumulationFloatActive || player.onGround()) {
            accumulationFloatActive = true;
            accumulationDivePending = false;
            accumulationBaseY = player.getY();
        }

        if (accumulationDivePending) {
            Vec3 motion = player.getDeltaMovement();
            player.setDeltaMovement(motion.x, Math.min(motion.y, -ACCUMULATION_DIVE_SPEED), motion.z);
            player.setOnGround(false);
            player.hurtMarked = true;
            return;
        }

        double accumulatedHeight = getAccumulatedHeight(player);
        if (accumulatedHeight < ACCUMULATION_MAX_HEIGHT) {
            double nextY = player.getY() + ACCUMULATION_RISE_STEP;
            sendTeleportPosition(player, player.getX(), nextY, player.getZ(), false);
            Vec3 motion = player.getDeltaMovement();
            player.setDeltaMovement(motion.x, Math.max(motion.y, ACCUMULATION_RISE_STEP), motion.z);
        } else {
            Vec3 motion = player.getDeltaMovement();
            player.setDeltaMovement(motion.x, Math.max(motion.y, 0.0), motion.z);
            player.setOnGround(false);
        }
        player.hurtMarked = true;
    }

    private String getAccumulationStatus(LocalPlayer player) {
        if (!accumulationMode) return statusText;
        if (!accumulationFloatActive) return "累积待机";
        double accumulatedHeight = getAccumulatedHeight(player);
        if (accumulationDivePending) {
            return String.format("下砸%.1f", accumulatedHeight);
        }
        return String.format("上积%.1f", accumulatedHeight);
    }

    private double getAccumulatedHeight(LocalPlayer player) {
        return Math.max(0.0, player.getY() - accumulationBaseY);
    }

    private void startAccumulationDive(LocalPlayer player, double accumulatedHeight) {
        accumulationDivePending = true;
        player.fallDistance = (float) Math.max(player.fallDistance, accumulatedHeight);
        Vec3 motion = player.getDeltaMovement();
        player.setDeltaMovement(motion.x, Math.min(motion.y, -ACCUMULATION_DIVE_SPEED), motion.z);
        player.setOnGround(false);
        player.hurtMarked = true;
    }

    private void finishLeftSmashAttack(Minecraft client, LocalPlayer player) {
        int prevSlot = player.getInventory().getSelectedSlot();
        if (prevSlot != leftSmashMaceSlot && leftSmashMaceSlot >= 0) {
            player.getInventory().setSelectedSlot(leftSmashMaceSlot);
        }

        Vec3 motion = player.getDeltaMovement();
        player.setDeltaMovement(motion.x * 0.15, Math.min(motion.y, -teleportSmashSpeed), motion.z * 0.15);
        player.hurtMarked = true;

        boolean aligned = isAttackAligned(player, pendingLeftSmashTarget);
        boolean smashReady = canAttemptSmash(player);
        if (!aligned) {
            stopLeftSmash();
            statusText = "左砸未贴脸";
            return;
        }
        if (!smashReady) {
            stopLeftSmash();
            statusText = "左砸失败";
            return;
        }

        if (client.gameMode != null) {
            client.gameMode.attack(player, pendingLeftSmashTarget);
            player.swing(InteractionHand.MAIN_HAND);
            lastAttackTick = player.tickCount;
            statusText = "重锤重击";
        }

        int nextSlot = leftSmashHadSwordCadence ? leftSmashSwordSlot : prevSlot;
        if (nextSlot >= 0 && nextSlot < 9 && nextSlot != leftSmashMaceSlot) {
            restoreSlot = nextSlot;
            restoreTicks = 1;
        }
        stopLeftSmash();
    }

    private void sendTeleportPosition(LocalPlayer player, double x, double y, double z, boolean onGround) {
        player.setPos(x, y, z);
        player.setOnGround(onGround);
        player.connection.send(new ServerboundMovePlayerPacket.PosRot(
            x, y, z, player.getYRot(), player.getXRot(), onGround, player.horizontalCollision));
    }

    private void stopLeftSmash() {
        leftSmashActive = false;
        leftSmashDescending = false;
        pendingLeftSmashTarget = null;
        leftSmashSwordSlot = -1;
        leftSmashMaceSlot = -1;
        leftSmashHadSwordCadence = false;
    }

    private void stopAccumulationFloat() {
        accumulationFloatActive = false;
        accumulationDivePending = false;
        accumulationBaseY = 0.0;
    }

    private boolean isAttackAligned(LocalPlayer player, LivingEntity target) {
        Vec3 eyePos = player.getEyePosition(1.0f);
        Vec3 targetCenter = target.position().add(0, target.getBbHeight() * 0.55, 0);
        double distance = eyePos.distanceTo(targetCenter);
        if (distance > MELEE_REACH) return false;

        Vec3 lookVec = player.getViewVector(1.0f);
        Vec3 toTarget = targetCenter.subtract(eyePos).normalize();
        double dot = lookVec.dot(toTarget);
        double angle = Math.toDegrees(Math.acos(Mth.clamp(dot, -1.0, 1.0)));

        double hitboxSize = Math.max(target.getBbWidth(), target.getBbHeight()) / 2.0;
        double hitboxAngle = Math.toDegrees(Math.atan2(hitboxSize + 0.25, distance));
        return angle <= Math.max(hitboxAngle, 10.0);
    }

    private boolean canAttemptSmash(LocalPlayer player) {
        return player.fallDistance >= minFallDistance
            && !player.onGround()
            && !player.isInWater()
            && !player.isInLava()
            && !player.isFallFlying()
            && player.getVehicle() == null
            && !player.hasEffect(MobEffects.SLOW_FALLING);
    }

    private int findBestSwordSlot(LocalPlayer player) {
        int bestSlot = -1;
        float bestScore = 0;
        for (int i = 0; i < 9; i++) {
            ItemStack stack = player.getInventory().getItem(i);
            float score = getSwordScore(stack.getItem());
            if (score > bestScore) {
                bestScore = score;
                bestSlot = i;
            }
        }
        return bestSlot;
    }

    private int findBestMaceSlot(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            ItemStack stack = player.getInventory().getItem(i);
            if (stack.getItem() == Items.MACE) {
                return i;
            }
        }
        return -1;
    }

    private static float getSwordScore(Item item) {
        if (item == Items.NETHERITE_SWORD) return 8;
        if (item == Items.DIAMOND_SWORD) return 7;
        if (item == Items.IRON_SWORD) return 6;
        if (item == Items.STONE_SWORD) return 5;
        if (item == Items.GOLDEN_SWORD) return 4;
        if (item == Items.WOODEN_SWORD) return 4;
        return 0;
    }

    public boolean isEnabled() { return enabled; }

    public void toggleEnabled() {
        setEnabled(!enabled);
    }

    public void setEnabled(boolean enabled) {
        if (this.enabled == enabled) return;
        this.enabled = enabled;
        if (!enabled) {
            Minecraft client = Minecraft.getInstance();
            if (client.player != null && restoreSlot >= 0 && restoreSlot < 9) {
                client.player.getInventory().setSelectedSlot(restoreSlot);
            }
            stopLeftSmash();
            stopAccumulationFloat();
            currentTarget = null;
            restoreSlot = -1;
            restoreTicks = 0;
            statusText = "关闭";
        } else {
            statusText = "待机";
        }
        Mcclient.LOGGER.info("自动重锤PvP {}", enabled ? "启用" : "禁用");
    }

    public double getRange() { return range; }
    public void setRange(double value) { this.range = Mth.clamp(value, MIN_RANGE, MAX_RANGE); }

    public double getFov() { return fov; }
    public void setFov(double value) { this.fov = Mth.clamp(value, MIN_FOV, MAX_FOV); }

    public double getSmoothness() { return smoothness; }
    public void setSmoothness(double value) { this.smoothness = Mth.clamp(value, MIN_SMOOTH, MAX_SMOOTH); }

    public double getMinFallDistance() { return minFallDistance; }
    public void setMinFallDistance(double value) {
        this.minFallDistance = Mth.clamp(value, MIN_FALL, MAX_FALL);
    }

    public boolean isFallbackNormalHit() { return fallbackNormalHit; }
    public void toggleFallbackNormalHit() { fallbackNormalHit = !fallbackNormalHit; }

    public boolean isAttackEntities() { return attackEntities; }
    public void toggleAttackEntities() { attackEntities = !attackEntities; }

    public boolean isLeftClickTeleportSmash() { return leftClickTeleportSmash; }
    public void toggleLeftClickTeleportSmash() { leftClickTeleportSmash = !leftClickTeleportSmash; }

    public boolean isAccumulationMode() { return accumulationMode; }
    public void toggleAccumulationMode() { accumulationMode = !accumulationMode; }

    public double getTeleportSmashHeight() { return teleportSmashHeight; }
    public void setTeleportSmashHeight(double value) {
        this.teleportSmashHeight = Mth.clamp(value, MIN_TELEPORT_HEIGHT, MAX_TELEPORT_HEIGHT);
    }

    public double getTeleportSmashSpeed() { return teleportSmashSpeed; }
    public void setTeleportSmashSpeed(double value) {
        this.teleportSmashSpeed = Mth.clamp(value, MIN_TELEPORT_SPEED, MAX_TELEPORT_SPEED);
    }

    public LivingEntity getCurrentTarget() { return currentTarget; }

    public void reset() {
        range = 5.5;
        fov = 120.0;
        smoothness = 0.35;
        minFallDistance = 1.8;
        fallbackNormalHit = true;
        attackEntities = false;
        leftClickTeleportSmash = false;
        accumulationMode = false;
        teleportSmashHeight = 4.0;
        teleportSmashSpeed = 2.6;
        currentTarget = null;
        stopLeftSmash();
        stopAccumulationFloat();
        restoreSlot = -1;
        restoreTicks = 0;
        statusText = enabled ? "待机" : "关闭";
    }

    public String getFormattedStatus() {
        if (!enabled) return "关闭";

        Minecraft client = Minecraft.getInstance();
        LocalPlayer player = client.player;
        int swordSlot = player != null ? findBestSwordSlot(player) : -1;
        int maceSlot = player != null ? findBestMaceSlot(player) : -1;
        boolean holdingSword = player != null && swordSlot >= 0 && player.getInventory().getSelectedSlot() == swordSlot;
        String pair = holdingSword && maceSlot >= 0 ? "手持剑+锤" : (maceSlot >= 0 ? "仅锤" : "缺锤");
        String smash = player != null && canAttemptSmash(player) ? " §b砸" : "";
        String fallback = fallbackNormalHit ? " §7补刀" : "";
        String targetMode = attackEntities ? " §6实体" : " §9玩家";
        String leftClick = leftClickTeleportSmash ? " §c左砸" : "";
        String accumulation = accumulationMode ? " §5累积" : "";
        String teleport = leftClickTeleportSmash
            ? String.format(" §d左砸%.1f S%.2f", teleportSmashHeight, teleportSmashSpeed)
            : "";
        String target = currentTarget != null ? " §e" + currentTarget.getName().getString() : "";
        String activeStatus = accumulationFloatActive ? getAccumulationStatus(player) : statusText;
        return String.format("%s R%.1f F%.0f 落%.1f%s%s%s%s%s%s §7%s%s",
            pair, range, fov, minFallDistance, fallback, smash, targetMode, leftClick, accumulation, teleport, activeStatus, target);
    }

    public static double getMinRange() { return MIN_RANGE; }
    public static double getMaxRange() { return MAX_RANGE; }
    public static double getMinFov() { return MIN_FOV; }
    public static double getMaxFov() { return MAX_FOV; }
    public static double getMinSmooth() { return MIN_SMOOTH; }
    public static double getMaxSmooth() { return MAX_SMOOTH; }
    public static double getMinFall() { return MIN_FALL; }
    public static double getMaxFall() { return MAX_FALL; }
    public static double getMinTeleportHeight() { return MIN_TELEPORT_HEIGHT; }
    public static double getMaxTeleportHeight() { return MAX_TELEPORT_HEIGHT; }
    public static double getMinTeleportSpeed() { return MIN_TELEPORT_SPEED; }
    public static double getMaxTeleportSpeed() { return MAX_TELEPORT_SPEED; }
    public boolean isLeftSmashActive() { return leftSmashActive; }
    public boolean isAccumulationFloatActive() { return accumulationFloatActive; }
    public boolean isMovementOverrideActive() { return leftSmashActive; }
    public boolean isGravityOverrideActive() { return leftSmashActive || accumulationFloatActive; }
}

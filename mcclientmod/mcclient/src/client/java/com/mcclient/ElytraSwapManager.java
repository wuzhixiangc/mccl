package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.protocol.game.ServerboundPlayerCommandPacket;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.phys.Vec3;

import java.util.Set;

public class ElytraSwapManager {
    private static ElytraSwapManager instance;

    private static final int CHEST_SLOT = 6;
    private static final Set<net.minecraft.world.item.Item> CHESTPLATES = Set.of(
        Items.LEATHER_CHESTPLATE, Items.CHAINMAIL_CHESTPLATE,
        Items.IRON_CHESTPLATE, Items.GOLDEN_CHESTPLATE,
        Items.DIAMOND_CHESTPLATE, Items.NETHERITE_CHESTPLATE
    );

    private boolean enabled = false;
    private boolean autoSwap = false;
    private boolean boostSwap = false;
    private int swapCooldown = 0;
    private boolean wasOnGround = true;
    private boolean wasFallFlying = false;
    private int fallTicks = 0;
    private int swapCount = 0;

    private enum BoostState { IDLE, FLYING, BOOSTING, GLIDING }
    private BoostState boostState = BoostState.IDLE;
    private double prevSpeed = 0;
    private double speedAtSwap = 0;
    private int accelTicks = 0;
    private int decelTicks = 0;
    private int flyingTicks = 0;

    private int pendingFlyActivation = 0;

    private static final double REEQUIP_SPEED_RATIO = 0.4;
    private static final double REEQUIP_MIN_SPEED = 0.25;

    public static ElytraSwapManager getInstance() {
        if (instance == null) instance = new ElytraSwapManager();
        return instance;
    }

    public void tick() {
        if (!enabled) return;

        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.level == null || mc.gameMode == null) return;

        LocalPlayer player = mc.player;

        if (swapCooldown > 0) {
            swapCooldown--;
        }

        if (pendingFlyActivation > 0) {
            pendingFlyActivation--;
            if (pendingFlyActivation == 0) {
                activateElytraFlight(player);
            }
        }

        if (boostSwap) {
            tickBoostSwap(mc, player);
        } else if (autoSwap) {
            tickAutoSwap(mc, player);
        }

        prevSpeed = getHorizontalSpeed(player);
        wasOnGround = player.onGround();
        wasFallFlying = player.isFallFlying();
    }

    private void activateElytraFlight(LocalPlayer player) {
        if (player.onGround() || player.isInWater() || player.isFallFlying()) return;
        ItemStack chest = player.getItemBySlot(EquipmentSlot.CHEST);
        if (!chest.is(Items.ELYTRA)) return;
        player.connection.send(new ServerboundPlayerCommandPacket(
            player, ServerboundPlayerCommandPacket.Action.START_FALL_FLYING));
    }

    private void tickBoostSwap(Minecraft mc, LocalPlayer player) {
        if (player.containerMenu.containerId != 0) return;

        ItemStack chestItem = player.getItemBySlot(EquipmentSlot.CHEST);
        boolean wearingElytra = chestItem.is(Items.ELYTRA);
        boolean wearingChestplate = isChestplate(chestItem);
        double speed = getHorizontalSpeed(player);
        double accel = speed - prevSpeed;

        if (player.onGround()) {
            if (boostState == BoostState.GLIDING) {
                if (wearingElytra && swapCooldown <= 0) {
                    int slot = findChestplateInInventory(player);
                    if (slot != -1) {
                        performSwap(mc, player, slot);
                    }
                }
            }
            boostState = BoostState.IDLE;
            accelTicks = 0;
            decelTicks = 0;
            flyingTicks = 0;
            return;
        }

        switch (boostState) {
            case IDLE -> {
                if (wearingElytra && player.isFallFlying()) {
                    boostState = BoostState.FLYING;
                    flyingTicks = 0;
                    accelTicks = 0;
                    decelTicks = 0;
                }
            }
            case FLYING -> {
                if (!player.isFallFlying() || !wearingElytra) {
                    boostState = BoostState.IDLE;
                    break;
                }
                flyingTicks++;

                if (accel > 0.01) {
                    accelTicks++;
                    decelTicks = 0;
                } else {
                    decelTicks++;
                }

                boolean boostEnded = accelTicks >= 3 && decelTicks >= 2;
                boolean longFlight = flyingTicks >= 25 && speed > 0.5;

                if ((boostEnded || longFlight) && speed > 0.4 && swapCooldown <= 0) {
                    int slot = findChestplateInInventory(player);
                    if (slot != -1) {
                        speedAtSwap = speed;
                        performSwap(mc, player, slot);
                        boostState = BoostState.GLIDING;
                    }
                }
            }
            case GLIDING -> {
                if (wearingElytra) {
                    boostState = BoostState.FLYING;
                    flyingTicks = 0;
                    accelTicks = 0;
                    decelTicks = 0;
                    break;
                }

                boolean needReequip = false;
                if (speed < REEQUIP_MIN_SPEED) {
                    needReequip = true;
                } else if (speedAtSwap > 0 && speed < speedAtSwap * REEQUIP_SPEED_RATIO) {
                    needReequip = true;
                } else if (player.getDeltaMovement().y < -0.6 && speed < 0.4) {
                    needReequip = true;
                }

                if (needReequip && swapCooldown <= 0) {
                    int slot = findElytraInInventory(player);
                    if (slot != -1) {
                        performSwap(mc, player, slot);
                        pendingFlyActivation = 2;
                        boostState = BoostState.IDLE;
                    }
                }
            }
        }
    }

    private void tickAutoSwap(Minecraft mc, LocalPlayer player) {
        if (swapCooldown > 0) return;
        if (player.containerMenu.containerId != 0) return;

        ItemStack chestItem = player.getItemBySlot(EquipmentSlot.CHEST);
        boolean wearingElytra = chestItem.is(Items.ELYTRA);
        boolean wearingChestplate = isChestplate(chestItem);

        if (player.onGround() && !wasOnGround && wearingElytra) {
            int slot = findChestplateInInventory(player);
            if (slot != -1) {
                performSwap(mc, player, slot);
                return;
            }
        }

        if (!player.onGround() && !player.isFallFlying()
                && !player.isInWater() && !player.isInLava()) {
            if (wearingChestplate) {
                fallTicks++;
                if (fallTicks >= 10) {
                    int slot = findElytraInInventory(player);
                    if (slot != -1) {
                        performSwap(mc, player, slot);
                        fallTicks = 0;
                        return;
                    }
                }
            } else {
                fallTicks = 0;
            }
        } else {
            fallTicks = 0;
        }

        if (wasFallFlying && !player.isFallFlying() && player.onGround() && wearingElytra) {
            int slot = findChestplateInInventory(player);
            if (slot != -1) {
                performSwap(mc, player, slot);
            }
        }
    }

    public void manualSwap() {
        if (!enabled) return;
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.gameMode == null) return;

        LocalPlayer player = mc.player;
        if (player.containerMenu.containerId != 0) return;
        if (swapCooldown > 0) return;

        ItemStack chestItem = player.getItemBySlot(EquipmentSlot.CHEST);

        if (chestItem.is(Items.ELYTRA)) {
            int slot = findChestplateInInventory(player);
            if (slot != -1) {
                performSwap(mc, player, slot);
            }
        } else {
            int slot = findElytraInInventory(player);
            if (slot != -1) {
                performSwap(mc, player, slot);
            }
        }
    }

    private void performSwap(Minecraft mc, LocalPlayer player, int inventorySlot) {
        int containerSlot = inventorySlotToContainer(inventorySlot);
        mc.gameMode.handleInventoryMouseClick(0, containerSlot, 0, ClickType.PICKUP, player);
        mc.gameMode.handleInventoryMouseClick(0, CHEST_SLOT, 0, ClickType.PICKUP, player);
        mc.gameMode.handleInventoryMouseClick(0, containerSlot, 0, ClickType.PICKUP, player);
        swapCooldown = 3;
        swapCount++;
    }

    private double getHorizontalSpeed(LocalPlayer player) {
        Vec3 vel = player.getDeltaMovement();
        return Math.sqrt(vel.x * vel.x + vel.z * vel.z);
    }

    private int findElytraInInventory(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (player.getInventory().getItem(i).is(Items.ELYTRA)) return i;
        }
        for (int i = 9; i < 36; i++) {
            if (player.getInventory().getItem(i).is(Items.ELYTRA)) return i;
        }
        return -1;
    }

    private int findChestplateInInventory(LocalPlayer player) {
        for (int i = 0; i < 9; i++) {
            if (isChestplate(player.getInventory().getItem(i))) return i;
        }
        for (int i = 9; i < 36; i++) {
            if (isChestplate(player.getInventory().getItem(i))) return i;
        }
        return -1;
    }

    private boolean isChestplate(ItemStack stack) {
        return CHESTPLATES.contains(stack.getItem());
    }

    private int inventorySlotToContainer(int invSlot) {
        if (invSlot < 9) return 36 + invSlot;
        return invSlot;
    }

    public boolean isEnabled() { return enabled; }
    public void setEnabled(boolean enabled) { this.enabled = enabled; }
    public void toggleEnabled() { this.enabled = !this.enabled; }

    public boolean isAutoSwap() { return autoSwap; }
    public void setAutoSwap(boolean autoSwap) { this.autoSwap = autoSwap; }
    public void toggleAutoSwap() { this.autoSwap = !this.autoSwap; }

    public boolean isBoostSwap() { return boostSwap; }
    public void setBoostSwap(boolean boostSwap) { this.boostSwap = boostSwap; }
    public void toggleBoostSwap() { this.boostSwap = !this.boostSwap; }

    public int getSwapCount() { return swapCount; }

    public String getFormattedStatus() {
        if (!enabled) return "§c关闭";
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null) return "§a开";

        ItemStack chestItem = mc.player.getItemBySlot(EquipmentSlot.CHEST);
        String wearing = chestItem.is(Items.ELYTRA) ? "鞘翅" : isChestplate(chestItem) ? "胸甲" : "无";
        String mode = boostSwap ? "省耐久" : autoSwap ? "自动" : "手动";
        String stateStr = "";
        if (boostSwap) {
            stateStr = switch (boostState) {
                case FLYING -> " §e飞行中";
                case GLIDING -> " §b滑行中";
                default -> "";
            };
        }
        return String.format("§a%s §7[%s]%s §8x%d", wearing, mode, stateStr, swapCount);
    }
}

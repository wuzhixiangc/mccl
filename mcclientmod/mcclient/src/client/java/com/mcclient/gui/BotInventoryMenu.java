package com.mcclient.gui;

import com.mcclient.BotInventorySlot;
import com.mcclient.BotProfile;
import io.netty.buffer.Unpooled;
import net.minecraft.client.Minecraft;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.world.Container;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

public class BotInventoryMenu extends AbstractContainerMenu {
    private static final int CONTAINER_SIZE = 54;
    private static final int INVENTORY_SIZE = 27;
    private static final int HOTBAR_SIZE = 9;

    private final SimpleContainer containerItems = new SimpleContainer(CONTAINER_SIZE);
    private final SimpleContainer inventoryItems = new SimpleContainer(INVENTORY_SIZE);
    private final SimpleContainer hotbarItems = new SimpleContainer(HOTBAR_SIZE);
    private final int[] containerBotSlots = new int[CONTAINER_SIZE];
    private final int[] inventoryBotSlots = new int[INVENTORY_SIZE];
    private final int[] hotbarBotSlots = new int[HOTBAR_SIZE];

    public BotInventoryMenu(BotProfile bot) {
        super(MenuType.GENERIC_9x6, 0);
        addGrid(containerItems, 0, CONTAINER_SIZE, 8, 18);
        addGrid(inventoryItems, 0, INVENTORY_SIZE, 8, 140);
        addGrid(hotbarItems, 0, HOTBAR_SIZE, 8, 198);
        refreshFrom(bot);
    }

    public void refreshFrom(BotProfile bot) {
        List<ItemStack> rawSlots = decodeRawWindowSlots(bot);
        if (rawSlots != null) {
            fillFromRawSlots(bot, rawSlots);
            return;
        }
        fillContainer(containerItems, bot.containerSlots(), CONTAINER_SIZE, containerBotSlots);
        fillContainer(inventoryItems, bot.inventorySlots(), INVENTORY_SIZE, inventoryBotSlots);
        fillContainer(hotbarItems, bot.hotbarSlots(), HOTBAR_SIZE, hotbarBotSlots);
    }

    public int botContainerSlotForMenuSlot(int menuSlot) {
        if (menuSlot < 0 || menuSlot >= CONTAINER_SIZE) return -1;
        return containerBotSlots[menuSlot];
    }

    public int hotbarIndexForMenuSlot(int menuSlot) {
        int start = CONTAINER_SIZE + INVENTORY_SIZE;
        int index = menuSlot - start;
        return index >= 0 && index < HOTBAR_SIZE ? index : -1;
    }

    public int botSlotForMenuSlot(int menuSlot) {
        if (menuSlot < 0) return -1;
        if (menuSlot < CONTAINER_SIZE) {
            return containerBotSlots[menuSlot];
        }
        int inventoryIndex = menuSlot - CONTAINER_SIZE;
        if (inventoryIndex >= 0 && inventoryIndex < INVENTORY_SIZE) {
            return inventoryBotSlots[inventoryIndex];
        }
        int hotbarIndex = inventoryIndex - INVENTORY_SIZE;
        if (hotbarIndex >= 0 && hotbarIndex < HOTBAR_SIZE) {
            return hotbarBotSlots[hotbarIndex];
        }
        return -1;
    }

    @Override
    public ItemStack quickMoveStack(Player player, int index) {
        return ItemStack.EMPTY;
    }

    @Override
    public boolean stillValid(Player player) {
        return true;
    }

    private void addGrid(Container container, int startSlot, int size, int x, int y) {
        for (int i = 0; i < size; i++) {
            addSlot(new Slot(container, startSlot + i, x + (i % 9) * 18, y + (i / 9) * 18));
        }
    }

    private void fillContainer(SimpleContainer target, List<BotInventorySlot> source, int size, int[] slotMap) {
        for (int i = 0; i < size; i++) {
            BotInventorySlot slot = i < source.size() ? source.get(i) : null;
            target.setItem(i, toItemStack(slot));
            if (slotMap != null) {
                slotMap[i] = slot == null ? i : slot.slot();
            }
        }
        target.setChanged();
    }

    private ItemStack toItemStack(BotInventorySlot slot) {
        if (slot == null || !slot.present()) return ItemStack.EMPTY;
        ItemStack decoded = decodeRawSlot(slot.rawSlotHex());
        if (!decoded.isEmpty()) return decoded;
        return ItemStack.EMPTY;
    }

    private ItemStack decodeRawSlot(String rawSlotHex) {
        if (rawSlotHex == null || rawSlotHex.isBlank()) return ItemStack.EMPTY;
        Minecraft client = Minecraft.getInstance();
        if (client.level == null) return ItemStack.EMPTY;
        try {
            byte[] raw = hexToBytes(rawSlotHex);
            RegistryFriendlyByteBuf buffer = new RegistryFriendlyByteBuf(Unpooled.wrappedBuffer(raw), client.level.registryAccess());
            return ItemStack.OPTIONAL_STREAM_CODEC.decode(buffer);
        } catch (RuntimeException ex) {
            return ItemStack.EMPTY;
        }
    }

    private List<ItemStack> decodeRawWindowSlots(BotProfile bot) {
        if (bot.rawWindowItemsHex().isBlank()) return null;
        Minecraft client = Minecraft.getInstance();
        if (client.level == null) return null;
        try {
            RegistryFriendlyByteBuf buffer = new RegistryFriendlyByteBuf(
                Unpooled.wrappedBuffer(hexToBytes(bot.rawWindowItemsHex())), client.level.registryAccess());
            int count = buffer.readVarInt();
            List<ItemStack> stacks = new ArrayList<>(count);
            for (int i = 0; i < count; i++) {
                stacks.add(ItemStack.OPTIONAL_STREAM_CODEC.decode(buffer));
            }
            for (Map.Entry<Integer, String> entry : bot.rawSlotUpdates().entrySet()) {
                int slot = entry.getKey();
                if (slot >= 0 && slot < stacks.size()) {
                    stacks.set(slot, decodeRawSlot(entry.getValue()));
                }
            }
            return stacks;
        } catch (RuntimeException ex) {
            return null;
        }
    }

    private void fillFromRawSlots(BotProfile bot, List<ItemStack> rawSlots) {
        int totalSlots = rawSlots.size();
        if (bot.hasOpenContainer() && totalSlots > 36) {
            int playerStart = Math.max(0, totalSlots - 36);
            fillRawRange(containerItems, rawSlots, 0, Math.min(playerStart, CONTAINER_SIZE), containerBotSlots);
            fillRawRange(inventoryItems, rawSlots, playerStart, INVENTORY_SIZE, inventoryBotSlots);
            fillRawRange(hotbarItems, rawSlots, playerStart + INVENTORY_SIZE, HOTBAR_SIZE, hotbarBotSlots);
        } else {
            clearContainer(containerItems, containerBotSlots);
            fillRawRange(inventoryItems, rawSlots, 9, INVENTORY_SIZE, inventoryBotSlots);
            fillRawRange(hotbarItems, rawSlots, 36, HOTBAR_SIZE, hotbarBotSlots);
        }
    }

    private void fillRawRange(SimpleContainer target, List<ItemStack> rawSlots, int startSlot, int size, int[] slotMap) {
        for (int i = 0; i < size; i++) {
            int rawSlot = startSlot + i;
            ItemStack stack = rawSlot >= 0 && rawSlot < rawSlots.size() ? rawSlots.get(rawSlot) : ItemStack.EMPTY;
            target.setItem(i, stack.copy());
            if (slotMap != null) {
                slotMap[i] = rawSlot;
            }
        }
        target.setChanged();
    }

    private void clearContainer(SimpleContainer target, int[] slotMap) {
        for (int i = 0; i < target.getContainerSize(); i++) {
            target.setItem(i, ItemStack.EMPTY);
            if (slotMap != null) {
                slotMap[i] = -1;
            }
        }
        target.setChanged();
    }

    private byte[] hexToBytes(String value) {
        int length = value.length();
        if (length % 2 != 0) return new byte[0];
        byte[] bytes = new byte[length / 2];
        for (int i = 0; i < length; i += 2) {
            bytes[i / 2] = (byte) Integer.parseInt(value.substring(i, i + 2), 16);
        }
        return bytes;
    }
}

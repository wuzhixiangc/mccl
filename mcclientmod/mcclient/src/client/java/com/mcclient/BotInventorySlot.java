package com.mcclient;

public record BotInventorySlot(int slot, int itemId, int count, String label, String rawSlotHex) {
    public BotInventorySlot(int slot, int itemId, int count, String label) {
        this(slot, itemId, count, label, "");
    }

    public boolean present() {
        return (itemId > 0 || rawSlotHex != null && !rawSlotHex.isBlank()) && count > 0;
    }

    public String displayName() {
        if (!present()) return "";
        String text = label == null || label.isBlank() ? "id:" + itemId : label;
        return text + " x" + count;
    }
}

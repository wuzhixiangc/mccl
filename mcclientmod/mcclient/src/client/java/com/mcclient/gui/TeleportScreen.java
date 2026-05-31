package com.mcclient.gui;

import com.mcclient.Mcclient;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

public class TeleportScreen extends Screen {
    private final Screen parent;
    private EditBox xField;
    private EditBox yField;
    private EditBox zField;
    private String errorMessage;

    public TeleportScreen(Screen parent) {
        super(Component.literal("传送设置"));
        this.parent = parent;
    }

    @Override
    protected void init() {
        super.init();

        int centerX = this.width / 2;
        int startY = this.height / 2 - 50;
        int fieldWidth = 120;

        Minecraft client = Minecraft.getInstance();
        String curX = "", curY = "", curZ = "";
        if (client.player != null) {
            curX = String.valueOf(Math.round(client.player.getX()));
            curY = String.valueOf(Math.round(client.player.getY()));
            curZ = String.valueOf(Math.round(client.player.getZ()));
        }

        xField = new EditBox(this.font, centerX - fieldWidth / 2, startY, fieldWidth, 20, Component.literal("X"));
        xField.setMaxLength(16);
        xField.setValue(curX);
        xField.setHint(Component.literal("X 坐标"));
        xField.setResponder(s -> errorMessage = null);
        this.addRenderableWidget(xField);

        yField = new EditBox(this.font, centerX - fieldWidth / 2, startY + 28, fieldWidth, 20, Component.literal("Y"));
        yField.setMaxLength(16);
        yField.setValue(curY);
        yField.setHint(Component.literal("Y 坐标（高度）"));
        yField.setResponder(s -> errorMessage = null);
        this.addRenderableWidget(yField);

        zField = new EditBox(this.font, centerX - fieldWidth / 2, startY + 56, fieldWidth, 20, Component.literal("Z"));
        zField.setMaxLength(16);
        zField.setValue(curZ);
        zField.setHint(Component.literal("Z 坐标"));
        zField.setResponder(s -> errorMessage = null);
        this.addRenderableWidget(zField);

        this.addRenderableWidget(Button.builder(
            Component.literal("传送"),
            button -> teleport()
        ).bounds(centerX - 102, startY + 90, 100, 20).build());

        this.addRenderableWidget(Button.builder(
            Component.literal("取消"),
            button -> this.onClose()
        ).bounds(centerX + 2, startY + 90, 100, 20).build());
    }

    private boolean isValidCoordinate(String s) {
        if (s.isEmpty()) return false;
        if (s.equals("~")) return true;
        if (s.startsWith("~")) {
            try {
                Double.parseDouble(s.substring(1));
                return true;
            } catch (NumberFormatException e) {
                return false;
            }
        }
        try {
            Double.parseDouble(s);
            return true;
        } catch (NumberFormatException e) {
            return false;
        }
    }

    private void teleport() {
        Minecraft client = Minecraft.getInstance();
        if (client.player == null || client.player.connection == null) return;

        String x = xField.getValue().trim();
        String y = yField.getValue().trim();
        String z = zField.getValue().trim();

        if (x.isEmpty() || y.isEmpty() || z.isEmpty()) {
            errorMessage = "§c请填写所有坐标";
            return;
        }

        if (!isValidCoordinate(x) || !isValidCoordinate(y) || !isValidCoordinate(z)) {
            errorMessage = "§c坐标格式无效（支持数字或 ~ 相对坐标）";
            return;
        }

        client.player.connection.sendCommand("tp " + x + " " + y + " " + z);
        Mcclient.LOGGER.info("传送到: {}, {}, {}", x, y, z);
        this.onClose();
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        int centerX = this.width / 2;
        int startY = this.height / 2 - 50;
        int fieldWidth = 120;

        guiGraphics.drawCenteredString(this.font, this.title, centerX, startY - 45, 0xFFFFFF);

        Minecraft client = Minecraft.getInstance();
        if (client.player != null) {
            String pos = String.format("当前位置: %.1f, %.1f, %.1f",
                client.player.getX(), client.player.getY(), client.player.getZ());
            guiGraphics.drawCenteredString(this.font, pos, centerX, startY - 30, 0x66FF66);
        }

        guiGraphics.drawString(this.font, "X", centerX - fieldWidth / 2 - 14, startY + 6, 0xFFAAAAAA);
        guiGraphics.drawString(this.font, "Y", centerX - fieldWidth / 2 - 14, startY + 34, 0xFFAAAAAA);
        guiGraphics.drawString(this.font, "Z", centerX - fieldWidth / 2 - 14, startY + 62, 0xFFAAAAAA);

        if (errorMessage != null) {
            guiGraphics.drawCenteredString(this.font, errorMessage, centerX, startY + 118, 0xFF5555);
        }

        guiGraphics.drawCenteredString(this.font, "§7需要OP权限或开启作弊才能传送",
            centerX, startY + 135, 0xFFFFFF);
        guiGraphics.drawCenteredString(this.font, "§8支持 ~ 相对坐标（如 ~ ~10 ~）",
            centerX, startY + 148, 0xFFFFFF);

        super.render(guiGraphics, mouseX, mouseY, partialTick);
    }

    @Override
    public void onClose() {
        if (this.minecraft != null) {
            this.minecraft.setScreen(parent);
        }
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }
}

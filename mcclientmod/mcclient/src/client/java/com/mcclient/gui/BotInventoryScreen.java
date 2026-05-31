package com.mcclient.gui;

import com.mcclient.BotManager;
import com.mcclient.BotProfile;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.renderer.RenderPipelines;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.inventory.Slot;
import org.lwjgl.glfw.GLFW;

public class BotInventoryScreen extends AbstractContainerScreen<BotInventoryMenu> {
    private static final Identifier CHEST_TEXTURE = Identifier.parse("textures/gui/container/generic_54.png");
    private static final int IMAGE_WIDTH = 176;
    private static final int IMAGE_HEIGHT = 222;

    private final Screen parent;
    private final BotProfile bot;

    public BotInventoryScreen(Screen parent, BotProfile bot) {
        super(new BotInventoryMenu(bot), playerInventory(), Component.literal("Bot背包: " + bot.name()));
        this.parent = parent;
        this.bot = bot;
        this.imageWidth = IMAGE_WIDTH;
        this.imageHeight = IMAGE_HEIGHT;
        this.inventoryLabelY = 128;
    }

    @Override
    protected void init() {
        super.init();
        int buttonY = Math.min(this.height - 24, this.topPos + this.imageHeight + 6);
        addButton(this.leftPos, buttonY, 42, 20, "刷新", () -> BotManager.getInstance().requestInventory(bot.name()));
        addButton(this.leftPos + 46, buttonY, 68, 20, "使用物品", () -> BotManager.getInstance().use(bot.name()));
        addButton(this.leftPos + 118, buttonY, 28, 20, "关箱", () -> BotManager.getInstance().closeContainer(bot.name()));
        addButton(this.leftPos + 150, buttonY, 26, 20, "完成", this::onClose);
        BotManager.getInstance().requestInventory(bot.name());
    }

    private void addButton(int x, int y, int w, int h, String label, Runnable action) {
        this.addRenderableWidget(Button.builder(Component.literal(label), button -> action.run()).bounds(x, y, w, h).build());
    }

    @Override
    public void render(GuiGraphics guiGraphics, int mouseX, int mouseY, float partialTick) {
        this.menu.refreshFrom(bot);
        super.render(guiGraphics, mouseX, mouseY, partialTick);
        String status = bot.hasOpenContainer()
            ? "window=" + bot.inventoryWindowId() + " type=" + bot.inventoryWindowType() + " state=" + bot.inventoryStateId()
            : "无打开容器，点“使用物品”触发特殊菜单";
        guiGraphics.drawCenteredString(this.font, status, this.width / 2, this.topPos - 12, 0xFFDDDDDD);
        this.renderTooltip(guiGraphics, mouseX, mouseY);
    }

    @Override
    protected void renderBg(GuiGraphics guiGraphics, float partialTick, int mouseX, int mouseY) {
        guiGraphics.blit(RenderPipelines.GUI_TEXTURED, CHEST_TEXTURE, this.leftPos, this.topPos,
            0.0f, 0.0f, IMAGE_WIDTH, IMAGE_HEIGHT, 256, 256);
    }

    @Override
    protected void slotClicked(Slot slot, int slotId, int button, ClickType clickType) {
        if (slot == null) return;
        int botSlot = this.menu.botSlotForMenuSlot(slotId);
        if (botSlot >= 0) {
            BotManager.getInstance().clickContainer(bot.name(), botSlot, button, clickMode(clickType));
            BotManager.getInstance().requestInventory(bot.name());
            return;
        }
    }

    private int clickMode(ClickType clickType) {
        return switch (clickType) {
            case PICKUP -> 0;
            case QUICK_MOVE -> 1;
            case SWAP -> 2;
            case CLONE -> 3;
            case THROW -> 4;
            case QUICK_CRAFT -> 5;
            case PICKUP_ALL -> 6;
        };
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int keyCode = event.key();
        if (keyCode >= GLFW.GLFW_KEY_1 && keyCode <= GLFW.GLFW_KEY_9) {
            BotManager.getInstance().slot(bot.name(), keyCode - GLFW.GLFW_KEY_1);
            return true;
        }
        if (keyCode >= GLFW.GLFW_KEY_KP_1 && keyCode <= GLFW.GLFW_KEY_KP_9) {
            BotManager.getInstance().slot(bot.name(), keyCode - GLFW.GLFW_KEY_KP_1);
            return true;
        }
        return super.keyPressed(event);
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

    private static Inventory playerInventory() {
        Minecraft client = Minecraft.getInstance();
        if (client.player == null) {
            throw new IllegalStateException("Bot inventory UI requires an in-game player");
        }
        return client.player.getInventory();
    }
}

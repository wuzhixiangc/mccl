package com.mcclient.mixin.client;

import com.mcclient.SocraticManager;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundDisguisedChatPacket;
import net.minecraft.network.protocol.game.ClientboundPlayerChatPacket;
import net.minecraft.network.protocol.game.ClientboundSystemChatPacket;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(ClientPacketListener.class)
public class ChatMessageMixin {

    @Inject(method = "handleSystemChat", at = @At("TAIL"))
    private void onSystemChat(ClientboundSystemChatPacket packet, CallbackInfo ci) {
        if (packet.overlay()) return;
        Component content = packet.content();
        if (content == null) return;
        SocraticManager.getInstance().onSystemMessage(content);
    }

    @Inject(method = "handleDisguisedChat", at = @At("TAIL"))
    private void onDisguisedChat(ClientboundDisguisedChatPacket packet, CallbackInfo ci) {
        Component content = packet.message();
        if (content == null) return;
        SocraticManager.getInstance().onSystemMessage(content);
    }

    @Inject(method = "handlePlayerChat", at = @At("TAIL"))
    private void onPlayerChat(ClientboundPlayerChatPacket packet, CallbackInfo ci) {
        Component content = packet.unsignedContent();
        if (content != null) {
            SocraticManager.getInstance().onSystemMessage(content);
            return;
        }
        String raw = packet.body().content();
        if (raw != null && !raw.isEmpty()) {
            SocraticManager.getInstance().onSystemMessage(Component.literal(raw));
        }
    }
}

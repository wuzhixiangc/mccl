package com.mcclient.mixin.client;

import com.mcclient.OptionsManager;
import net.minecraft.client.player.AbstractClientPlayer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(AbstractClientPlayer.class)
public class FovMixin {

    @Unique
    private static final Identifier SPEED_EFFECT_MOD =
        Identifier.fromNamespaceAndPath("minecraft", "effect.speed");
    @Unique
    private static final Identifier SLOW_EFFECT_MOD =
        Identifier.fromNamespaceAndPath("minecraft", "effect.slowness");

    @Unique
    private AttributeModifier mcclient$savedSpeed;
    @Unique
    private AttributeModifier mcclient$savedSlow;

    @Inject(method = "getFieldOfViewModifier", at = @At("HEAD"))
    private void beforeFov(CallbackInfoReturnable<Float> cir) {
        if (!OptionsManager.getInstance().isNoFovEffect()) return;
        AbstractClientPlayer player = (AbstractClientPlayer) (Object) this;
        AttributeInstance attr = player.getAttribute(Attributes.MOVEMENT_SPEED);
        if (attr == null) return;

        mcclient$savedSpeed = attr.getModifier(SPEED_EFFECT_MOD);
        mcclient$savedSlow = attr.getModifier(SLOW_EFFECT_MOD);
        if (mcclient$savedSpeed != null) attr.removeModifier(SPEED_EFFECT_MOD);
        if (mcclient$savedSlow != null) attr.removeModifier(SLOW_EFFECT_MOD);
    }

    @Inject(method = "getFieldOfViewModifier", at = @At("RETURN"))
    private void afterFov(CallbackInfoReturnable<Float> cir) {
        if (!OptionsManager.getInstance().isNoFovEffect()) return;
        AbstractClientPlayer player = (AbstractClientPlayer) (Object) this;
        AttributeInstance attr = player.getAttribute(Attributes.MOVEMENT_SPEED);
        if (attr == null) return;

        if (mcclient$savedSpeed != null) {
            attr.addTransientModifier(mcclient$savedSpeed);
            mcclient$savedSpeed = null;
        }
        if (mcclient$savedSlow != null) {
            attr.addTransientModifier(mcclient$savedSlow);
            mcclient$savedSlow = null;
        }
    }
}

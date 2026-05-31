package com.mcclient.mixin.client;

import com.mcclient.CrystalPvpManager;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.core.particles.ExplosionParticleInfo;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.network.protocol.game.ClientboundExplodePacket;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.random.WeightedList;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(ClientPacketListener.class)
public class ExplosionParticleMixin {

    @Redirect(method = "handleExplosion",
              at = @At(value = "INVOKE",
                       target = "Lnet/minecraft/client/multiplayer/ClientLevel;addParticle(Lnet/minecraft/core/particles/ParticleOptions;DDDDDD)V"))
    private void redirectExplosionParticle(ClientLevel level, ParticleOptions particle,
                                            double x, double y, double z,
                                            double xd, double yd, double zd) {
        if (!CrystalPvpManager.getInstance().isHideExplosion()) {
            level.addParticle(particle, x, y, z, xd, yd, zd);
        }
    }

    @Redirect(method = "handleExplosion",
              at = @At(value = "INVOKE",
                       target = "Lnet/minecraft/client/multiplayer/ClientLevel;trackExplosionEffects(Lnet/minecraft/world/phys/Vec3;FILnet/minecraft/util/random/WeightedList;)V"))
    private void redirectTrackExplosionEffects(ClientLevel level, Vec3 center, float radius,
                                                int blockCount,
                                                WeightedList<ExplosionParticleInfo> blockParticles) {
        if (!CrystalPvpManager.getInstance().isHideExplosion()) {
            level.trackExplosionEffects(center, radius, blockCount, blockParticles);
        }
    }

    @Redirect(method = "handleExplosion",
              at = @At(value = "INVOKE",
                       target = "Lnet/minecraft/client/multiplayer/ClientLevel;playLocalSound(DDDLnet/minecraft/sounds/SoundEvent;Lnet/minecraft/sounds/SoundSource;FFZ)V"))
    private void redirectExplosionSound(ClientLevel level, double x, double y, double z,
                                         SoundEvent sound, SoundSource source,
                                         float volume, float pitch, boolean distanceDelay) {
        if (!CrystalPvpManager.getInstance().isHideExplosion()) {
            level.playLocalSound(x, y, z, sound, source, volume, pitch, distanceDelay);
        }
    }
}

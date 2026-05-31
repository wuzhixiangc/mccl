package com.mcclient.compute;

public final class CombatPlanner {
    private CombatPlanner() {
    }

    public static PlannedAction nextCpvpAction(WorldSnapshot world, EntitySnapshot[] entities, PlayerSnapshot player, CombatOptions options) {
        if (player == null || player.position() == null || entities == null) {
            return PlannedAction.none("missing_player_or_entities");
        }
        options = options == null ? new CombatOptions(false, 96.0, 4.2, 3.1, 4.8) : options;
        EntitySnapshot crystal = nearestCrystal(entities, player.position(), Math.max(6.0, options.placeRange()));
        if (crystal != null) {
            return PlannedAction.attackEntity(crystal.id(), 100.0 - distance(player.position(), crystal.position()), "break_existing_crystal");
        }
        EntitySnapshot target = nearestPlayer(entities, player.position(), options.targetRange());
        if (target == null) {
            return PlannedAction.none("no_live_player");
        }
        double distance = distance(player.position(), target.position());
        if (distance > options.meleeRange()) {
            return PlannedAction.moveTo(target.position(), distance, distance > options.placeRange() + 1.8 ? "chase_target" : "close_distance");
        }
        return PlannedAction.attackEntity(target.id(), 100.0 - distance, "melee_range");
    }

    public static double explosionDamage(Vec3d explosion, Vec3d target, double radius) {
        if (explosion == null || target == null || radius <= 0.0) {
            return 0.0;
        }
        double distance = distance(explosion, target);
        if (distance >= radius) {
            return 0.0;
        }
        double impact = 1.0 - distance / radius;
        return (impact * impact + impact) * 7.0 * radius + 1.0;
    }

    private static EntitySnapshot nearestPlayer(EntitySnapshot[] entities, Vec3d origin, double maxDistance) {
        EntitySnapshot best = null;
        double bestDistance = Double.MAX_VALUE;
        for (EntitySnapshot entity : entities) {
            if (entity == null || entity.dead() || !entity.player()) {
                continue;
            }
            double distance = distance(origin, entity.position());
            if (distance <= maxDistance && distance < bestDistance) {
                best = entity;
                bestDistance = distance;
            }
        }
        return best;
    }

    private static EntitySnapshot nearestCrystal(EntitySnapshot[] entities, Vec3d origin, double maxDistance) {
        EntitySnapshot best = null;
        double bestDistance = Double.MAX_VALUE;
        for (EntitySnapshot entity : entities) {
            if (entity == null || entity.dead() || !entity.crystal()) {
                continue;
            }
            double distance = distance(origin, entity.position());
            if (distance <= maxDistance && distance < bestDistance) {
                best = entity;
                bestDistance = distance;
            }
        }
        return best;
    }

    private static double distance(Vec3d a, Vec3d b) {
        double dx = a.x() - b.x();
        double dy = a.y() - b.y();
        double dz = a.z() - b.z();
        return Math.sqrt(dx * dx + dy * dy + dz * dz);
    }
}

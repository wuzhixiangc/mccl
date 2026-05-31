package com.mcclient.compute;

import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

public final class WorldSnapshot {
    private final Map<Long, String> blocks;

    public WorldSnapshot(int[] xs, int[] ys, int[] zs, String[] names) {
        int count = Math.min(Math.min(xs.length, ys.length), Math.min(zs.length, names.length));
        this.blocks = new HashMap<>(Math.max(16, count * 2));
        for (int i = 0; i < count; i++) {
            this.blocks.put(key(xs[i], ys[i], zs[i]), normalize(names[i]));
        }
    }

    public int size() {
        return blocks.size();
    }

    public String blockName(int x, int y, int z) {
        return blocks.get(key(x, y, z));
    }

    public boolean isKnown(int x, int y, int z) {
        return blocks.containsKey(key(x, y, z));
    }

    public boolean isPassable(int x, int y, int z) {
        return isPassableName(blockName(x, y, z));
    }

    public boolean isSolidFloor(int x, int y, int z) {
        return isSolidFloorName(blockName(x, y, z));
    }

    public static boolean isPassableName(String name) {
        name = normalize(name);
        if (name == null) {
            return false;
        }
        return switch (name) {
            case "air", "cave_air", "void_air", "water", "seagrass", "tall_seagrass",
                "kelp", "kelp_plant", "short_grass", "tall_grass", "fern", "large_fern",
                "dead_bush", "sweet_berry_bush", "crimson_roots", "warped_roots",
                "nether_sprouts", "vine", "weeping_vines", "twisting_vines", "cobweb",
                "tripwire", "rail", "grass" -> true;
            default -> name.endsWith("_torch")
                || name.endsWith("_button")
                || name.endsWith("_lever")
                || name.endsWith("_sign")
                || name.endsWith("_wall_sign")
                || name.endsWith("_hanging_sign")
                || name.endsWith("_wall_hanging_sign")
                || name.endsWith("_banner")
                || name.endsWith("_wall_banner")
                || name.endsWith("_rail")
                || name.endsWith("_carpet")
                || name.endsWith("_flower")
                || name.endsWith("_sapling")
                || name.endsWith("_mushroom")
                || name.endsWith("_pressure_plate")
                || name.endsWith("_coral")
                || name.endsWith("_coral_fan")
                || name.endsWith("_coral_wall_fan");
        };
    }

    public static boolean isSolidFloorName(String name) {
        name = normalize(name);
        if (name == null || isPassableName(name)) {
            return false;
        }
        return !name.equals("lava")
            && !name.equals("fire")
            && !name.equals("soul_fire")
            && !name.equals("cactus")
            && !name.equals("powder_snow")
            && !name.contains("campfire");
    }

    private static String normalize(String name) {
        if (name == null || name.isBlank()) {
            return null;
        }
        String normalized = name.toLowerCase(Locale.ROOT);
        int index = normalized.indexOf(':');
        return index >= 0 ? normalized.substring(index + 1) : normalized;
    }

    private static long key(int x, int y, int z) {
        return (((long) x) & 0x3ffffffL) << 38
            | (((long) z) & 0x3ffffffL) << 12
            | (((long) y) & 0xfffL);
    }
}

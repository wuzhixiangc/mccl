package com.mcclient;

import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.boss.enderdragon.EndCrystal;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;

public final class AStarPathfinder {
    public record Options(int maxNodes, int horizontalLimit, int verticalResolveRange, boolean allowPartial) {
        public Options {
            maxNodes = Math.max(100, maxNodes);
            horizontalLimit = Math.max(4, horizontalLimit);
            verticalResolveRange = Math.max(1, verticalResolveRange);
        }
    }

    private record BodyKey(int x, int y, int z) {}

    public static final Options DEFAULT_OPTIONS = new Options(1400, 48, 8, false);
    public static final Options PARTIAL_OPTIONS = new Options(900, 48, 8, true);

    private AStarPathfinder() {
    }

    public static List<Vec3> findPath(LocalPlayer player, Vec3 from, Vec3 to) {
        return findPath(player, from, to, DEFAULT_OPTIONS);
    }

    public static List<Vec3> findPartialPath(LocalPlayer player, Vec3 from, Vec3 to) {
        return findPath(player, from, to, PARTIAL_OPTIONS);
    }

    public static List<Vec3> findPath(LocalPlayer player, Vec3 from, Vec3 to, Options options) {
        if (player == null || from == null || to == null || options == null) return List.of();
        SearchContext search = new SearchContext(player);
        if (search.routeClear(from, to)) return List.of(to);

        BlockPos start = nearestSpaceBlock(search, BlockPos.containing(from), options.verticalResolveRange());
        BlockPos goal = nearestSpaceBlock(search, BlockPos.containing(to), options.verticalResolveRange());
        if (start == null || goal == null) return List.of();

        Map<BlockPos, BlockPos> cameFrom = new HashMap<>();
        Map<BlockPos, Double> cost = new HashMap<>();
        Map<BlockPos, Double> priority = new HashMap<>();
        PriorityQueue<BlockPos> open = new PriorityQueue<>(
            Comparator.comparingDouble(pos -> priority.getOrDefault(pos, Double.MAX_VALUE)));

        cost.put(start, 0.0);
        priority.put(start, heuristic(start, goal));
        open.add(start);

        BlockPos best = start;
        double bestScore = options.allowPartial()
            ? partialProgressScore(start, start, goal)
            : heuristic(start, goal);
        int visited = 0;

        while (!open.isEmpty() && visited++ < options.maxNodes()) {
            BlockPos current = open.poll();
            double currentScore = options.allowPartial()
                ? partialProgressScore(start, current, goal)
                : heuristic(current, goal);
            if (currentScore < bestScore) {
                bestScore = currentScore;
                best = current;
            }
            if (current.equals(goal)) {
                best = current;
                break;
            }

            for (BlockPos next : neighbors(search, current, start, options.horizontalLimit())) {
                double nextCost = cost.get(current) + moveCost(current, next);
                if (nextCost >= cost.getOrDefault(next, Double.MAX_VALUE)) continue;
                cameFrom.put(next, current);
                cost.put(next, nextCost);
                priority.put(next, nextCost + heuristic(next, goal));
                open.add(next);
            }
        }

        if (!best.equals(goal) && (!options.allowPartial() || best.equals(start))) {
            return List.of();
        }

        List<BlockPos> blocks = reconstructBlocks(cameFrom, start, best);
        if (blocks.isEmpty() && !start.equals(best)) return List.of();

        List<Vec3> path = new ArrayList<>();
        Vec3 previous = from;
        for (BlockPos block : blocks) {
            Vec3 waypoint = centerFeet(block);
            if (!search.routeClear(previous, waypoint)) return List.of();
            path.add(waypoint);
            previous = waypoint;
        }

        if (best.equals(goal) && path.isEmpty()) {
            Vec3 waypoint = centerFeet(goal);
            if (!search.routeClear(from, waypoint)) return List.of();
            path.add(waypoint);
        }
        return smoothPath(search, from, path);
    }

    private static List<Vec3> smoothPath(SearchContext search, Vec3 from, List<Vec3> path) {
        if (path.size() <= 1) return path;
        List<Vec3> smoothed = new ArrayList<>();
        Vec3 anchor = from;
        int index = 0;
        while (index < path.size()) {
            int farthest = index;
            for (int i = path.size() - 1; i > index; i--) {
                if (search.routeClear(anchor, path.get(i))) {
                    farthest = i;
                    break;
                }
            }
            Vec3 waypoint = path.get(farthest);
            smoothed.add(waypoint);
            anchor = waypoint;
            index = farthest + 1;
        }
        return smoothed;
    }

    private static List<BlockPos> reconstructBlocks(Map<BlockPos, BlockPos> cameFrom, BlockPos start, BlockPos goal) {
        List<BlockPos> blocks = new ArrayList<>();
        BlockPos cursor = goal;
        while (!cursor.equals(start)) {
            blocks.add(0, cursor);
            cursor = cameFrom.get(cursor);
            if (cursor == null) return List.of();
        }
        return blocks;
    }

    private static List<BlockPos> neighbors(SearchContext search, BlockPos current, BlockPos start, int horizontalLimit) {
        List<BlockPos> result = new ArrayList<>();
        for (int dx = -1; dx <= 1; dx++) {
            for (int dy = -1; dy <= 1; dy++) {
                for (int dz = -1; dz <= 1; dz++) {
                    if (dx == 0 && dy == 0 && dz == 0) continue;
                    BlockPos next = current.offset(dx, dy, dz);
                    if (!withinHorizontalLimit(next, start, horizontalLimit)) continue;
                    if (!search.spaceClearAt(next)) continue;
                    if (!cornerMoveClear(search, current, dx, dy, dz)) continue;
                    if (!search.routeClear(centerFeet(current), centerFeet(next))) continue;
                    result.add(next);
                }
            }
        }
        return result;
    }

    private static boolean cornerMoveClear(
        SearchContext search,
        BlockPos current,
        int dx,
        int dy,
        int dz
    ) {
        if (dx != 0 && !search.spaceClearAt(current.offset(dx, 0, 0))) return false;
        if (dy != 0 && !search.spaceClearAt(current.offset(0, dy, 0))) return false;
        if (dz != 0 && !search.spaceClearAt(current.offset(0, 0, dz))) return false;
        if (dx != 0 && dz != 0) {
            if (!search.spaceClearAt(current.offset(dx, 0, dz))) return false;
        }
        if (dx != 0 && dy != 0) {
            if (!search.spaceClearAt(current.offset(dx, dy, 0))) return false;
        }
        if (dy != 0 && dz != 0) {
            if (!search.spaceClearAt(current.offset(0, dy, dz))) return false;
        }
        return true;
    }

    private static BlockPos nearestSpaceBlock(SearchContext search, BlockPos origin, int verticalRange) {
        BlockPos best = null;
        double bestScore = Double.MAX_VALUE;
        for (int radius = 0; radius <= 2; radius++) {
            for (int dx = -radius; dx <= radius; dx++) {
                for (int dz = -radius; dz <= radius; dz++) {
                    if (Math.max(Math.abs(dx), Math.abs(dz)) != radius) continue;
                    for (int dy = -verticalRange; dy <= verticalRange; dy++) {
                        BlockPos candidate = origin.offset(dx, dy, dz);
                        if (!search.spaceClearAt(candidate)) continue;
                        double score = Math.abs(dx) * 1.5 + Math.abs(dz) * 1.5 + Math.abs(dy) + (dy > 0 ? 1.0 : 0.0);
                        if (score < bestScore) {
                            bestScore = score;
                            best = candidate;
                        }
                    }
                }
            }
            if (best != null) return best;
        }
        return null;
    }

    private static boolean blocksPlayerBody(Entity entity) {
        return entity.isAlive() && (entity instanceof LivingEntity || entity instanceof EndCrystal);
    }

    private static boolean withinHorizontalLimit(BlockPos pos, BlockPos start, int horizontalLimit) {
        return Math.abs(pos.getX() - start.getX()) <= horizontalLimit
            && Math.abs(pos.getZ() - start.getZ()) <= horizontalLimit;
    }

    private static Vec3 centerFeet(BlockPos pos) {
        return new Vec3(pos.getX() + 0.5, pos.getY(), pos.getZ() + 0.5);
    }

    private static double moveCost(BlockPos from, BlockPos to) {
        double dx = from.getX() - to.getX();
        double dy = from.getY() - to.getY();
        double dz = from.getZ() - to.getZ();
        double base = Math.sqrt(dx * dx + dy * dy + dz * dz);
        base += Math.max(0, to.getY() - from.getY()) * 1.3;
        base += Math.max(0, from.getY() - to.getY()) * 0.2;
        return base;
    }

    private static double heuristic(BlockPos a, BlockPos b) {
        return Math.abs(a.getX() - b.getX())
            + Math.abs(a.getZ() - b.getZ())
            + Math.abs(a.getY() - b.getY()) * 0.35;
    }

    private static double partialProgressScore(BlockPos start, BlockPos current, BlockPos goal) {
        double horizontalToGoal = Math.abs(current.getX() - goal.getX()) + Math.abs(current.getZ() - goal.getZ());
        double verticalToGoal = Math.abs(current.getY() - goal.getY());
        double horizontalProgress = Math.abs(start.getX() - goal.getX()) + Math.abs(start.getZ() - goal.getZ()) - horizontalToGoal;
        return horizontalToGoal * 10.0 + verticalToGoal * 0.25 - horizontalProgress * 0.5;
    }

    private static final class SearchContext {
        private final LocalPlayer player;
        private final Level level;
        private final Map<BlockPos, Boolean> spaceClearCache = new HashMap<>();
        private final Map<BodyKey, Boolean> bodyClearCache = new HashMap<>();

        private SearchContext(LocalPlayer player) {
            this.player = player;
            this.level = player.level();
        }

        private boolean spaceClearAt(BlockPos feet) {
            return spaceClearCache.computeIfAbsent(feet, pos -> bodyClear(centerFeet(pos)));
        }

        private boolean routeClear(Vec3 from, Vec3 to) {
            Vec3 delta = to.subtract(from);
            double distance = delta.length();
            int steps = Math.max(1, (int) Math.ceil(distance / 0.45));
            for (int i = 1; i <= steps; i++) {
                double t = (double) i / steps;
                Vec3 sample = from.add(delta.scale(t));
                if (!bodyClear(sample)) return false;
            }
            return true;
        }

        private boolean bodyClear(Vec3 position) {
            BodyKey key = new BodyKey(
                (int) Math.floor(position.x * 4.0),
                (int) Math.floor(position.y * 4.0),
                (int) Math.floor(position.z * 4.0)
            );
            return bodyClearCache.computeIfAbsent(key, ignored -> computeBodyClear(position));
        }

        private boolean computeBodyClear(Vec3 position) {
            AABB box = new AABB(
                position.x - 0.30, position.y, position.z - 0.30,
                position.x + 0.30, position.y + 1.80, position.z + 0.30
            );
            int minX = (int) Math.floor(box.minX);
            int maxX = (int) Math.floor(box.maxX);
            int minY = (int) Math.floor(box.minY);
            int maxY = (int) Math.floor(box.maxY);
            int minZ = (int) Math.floor(box.minZ);
            int maxZ = (int) Math.floor(box.maxZ);
            for (int x = minX; x <= maxX; x++) {
                for (int y = minY; y <= maxY; y++) {
                    for (int z = minZ; z <= maxZ; z++) {
                        BlockPos pos = new BlockPos(x, y, z);
                        if (!level.getBlockState(pos).getCollisionShape(level, pos).isEmpty()) {
                            return false;
                        }
                    }
                }
            }
            return level.getEntities(player, box, AStarPathfinder::blocksPlayerBody).isEmpty();
        }
    }
}

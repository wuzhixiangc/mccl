package com.mcclient.compute;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.PriorityQueue;

public final class PathfinderService {
    private PathfinderService() {
    }

    public static Vec3d[] findPath(WorldSnapshot world, EntitySnapshot[] entities, PlayerSnapshot player, Vec3d from, Vec3d to, PathOptions options) {
        if (world == null || from == null || to == null) {
            return new Vec3d[0];
        }
        options = options == null ? new PathOptions(1800, 48, 8, 0) : options;
        BlockPos3 requestedStart = block(from);
        BlockPos3 requestedGoal = block(to);
        Integer startY = standY(world, requestedStart.x(), requestedStart.y(), requestedStart.z());
        BlockPos3 goal = nearestStand(world, requestedGoal.x(), requestedGoal.y(), requestedGoal.z(), 3);
        if (startY == null || goal == null) {
            return new Vec3d[0];
        }
        BlockPos3 start = new BlockPos3(requestedStart.x(), startY, requestedStart.z());
        int gx = goal.x();
        int gy = goal.y();
        int gz = goal.z();

        Map<BlockPos3, BlockPos3> cameFrom = new HashMap<>();
        Map<BlockPos3, Double> cost = new HashMap<>();
        Map<BlockPos3, Double> priority = new HashMap<>();
        PriorityQueue<BlockPos3> open = new PriorityQueue<>(Comparator.comparingDouble(pos -> priority.getOrDefault(pos, Double.MAX_VALUE)));
        cost.put(start, 0.0);
        priority.put(start, heuristic(start, goal));
        open.add(start);
        BlockPos3 best = start;
        double bestH = heuristic(start, goal);
        boolean reached = false;
        int visited = 0;
        while (!open.isEmpty() && visited++ < options.maxNodes()) {
            BlockPos3 current = open.poll();
            double currentH = heuristic(current, goal);
            if (currentH < bestH) {
                best = current;
                bestH = currentH;
            }
            if (currentH <= options.goalTolerance()) {
                best = current;
                reached = true;
                break;
            }
            int cx = current.x();
            int cy = current.y();
            int cz = current.z();
            for (int[] dir : DIRECTIONS) {
                int dx = dir[0];
                int dz = dir[1];
                int nx = cx + dx;
                int nz = cz + dz;
                if (Math.abs(nx - start.x()) > options.horizontalLimit() || Math.abs(nz - start.z()) > options.horizontalLimit()) {
                    continue;
                }
                for (int ny : new int[] {cy, cy + 1, cy - 1, cy - 2, cy - 3, cy - 4}) {
                    if (dx != 0 && dz != 0 && (!canStandAt(world, cx + dx, ny, cz) || !canStandAt(world, cx, ny, cz + dz))) {
                        continue;
                    }
                    if (!movementClear(world, cx, cy, cz, nx, ny, nz)) {
                        continue;
                    }
                    double step = dx != 0 && dz != 0 ? 1.42 : 1.0;
                    double verticalCost = Math.max(0, ny - cy) * 1.2 + Math.max(0, cy - ny) * 0.25;
                    BlockPos3 next = new BlockPos3(nx, ny, nz);
                    double nextCost = cost.get(current) + step + verticalCost;
                    if (nextCost >= cost.getOrDefault(next, Double.MAX_VALUE)) {
                        continue;
                    }
                    cost.put(next, nextCost);
                    cameFrom.put(next, current);
                    priority.put(next, nextCost + heuristic(next, goal));
                    open.add(next);
                }
            }
        }
        if (!reached && Math.abs(goal.x() - start.x()) <= options.horizontalLimit() && Math.abs(goal.z() - start.z()) <= options.horizontalLimit()) {
            return new Vec3d[0];
        }
        List<BlockPos3> blocks = reconstruct(cameFrom, start, best);
        Vec3d[] result = new Vec3d[blocks.size()];
        for (int i = 0; i < blocks.size(); i++) {
            BlockPos3 block = blocks.get(i);
            result[i] = new Vec3d(block.x() + 0.5, block.y(), block.z() + 0.5);
        }
        return result;
    }

    public static boolean canStandAt(WorldSnapshot world, int x, int y, int z) {
        return world != null && world.isSolidFloor(x, y - 1, z) && world.isPassable(x, y, z) && world.isPassable(x, y + 1, z);
    }

    public static boolean movementClear(WorldSnapshot world, int fromX, int fromY, int fromZ, int toX, int toY, int toZ) {
        if (!canStandAt(world, toX, toY, toZ)) {
            return false;
        }
        if (toY > fromY) {
            if (toY - fromY > 1 || !world.isPassable(fromX, fromY + 2, fromZ)) {
                return false;
            }
        }
        return toY >= fromY - 4;
    }

    private static Integer standY(WorldSnapshot world, int x, int y, int z) {
        for (int yy : new int[] {y, y + 1, y - 1, y + 2, y - 2, y - 3, y - 4, y - 5}) {
            if (canStandAt(world, x, yy, z)) {
                return yy;
            }
        }
        return null;
    }

    private static BlockPos3 nearestStand(WorldSnapshot world, int x, int y, int z, int radius) {
        BlockPos3 best = null;
        double bestDist = Double.MAX_VALUE;
        for (int r = 0; r <= radius; r++) {
            for (int ox = -r; ox <= r; ox++) {
                for (int oz = -r; oz <= r; oz++) {
                    if (Math.max(Math.abs(ox), Math.abs(oz)) != r) {
                        continue;
                    }
                    Integer sy = standY(world, x + ox, y, z + oz);
                    if (sy == null) {
                        continue;
                    }
                    double dist = ox * ox + oz * oz + Math.abs(sy - y) * 0.5;
                    if (dist < bestDist) {
                        bestDist = dist;
                        best = new BlockPos3(x + ox, sy, z + oz);
                    }
                }
            }
            if (best != null) {
                return best;
            }
        }
        return null;
    }

    private static List<BlockPos3> reconstruct(Map<BlockPos3, BlockPos3> cameFrom, BlockPos3 start, BlockPos3 goal) {
        List<BlockPos3> blocks = new ArrayList<>();
        BlockPos3 cursor = goal;
        while (!cursor.equals(start)) {
            blocks.add(0, cursor);
            cursor = cameFrom.get(cursor);
            if (cursor == null) {
                return List.of();
            }
        }
        return blocks;
    }

    private static double heuristic(BlockPos3 a, BlockPos3 b) {
        return Math.abs(a.x() - b.x()) + Math.abs(a.y() - b.y()) * 1.5 + Math.abs(a.z() - b.z());
    }

    private static BlockPos3 block(Vec3d vec) {
        return new BlockPos3((int) Math.floor(vec.x()), (int) Math.floor(vec.y()), (int) Math.floor(vec.z()));
    }

    private static final int[][] DIRECTIONS = new int[][] {
        {1, 0}, {-1, 0}, {0, 1}, {0, -1}, {1, 1}, {1, -1}, {-1, 1}, {-1, -1}
    };
}

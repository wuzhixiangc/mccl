package com.mcclient.compute;

public record PathOptions(int maxNodes, int horizontalLimit, int verticalResolveRange, int goalTolerance) {
    public PathOptions {
        maxNodes = Math.max(100, maxNodes);
        horizontalLimit = Math.max(4, horizontalLimit);
        verticalResolveRange = Math.max(1, verticalResolveRange);
        goalTolerance = Math.max(0, goalTolerance);
    }
}

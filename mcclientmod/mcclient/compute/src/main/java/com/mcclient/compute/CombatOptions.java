package com.mcclient.compute;

public record CombatOptions(boolean aggressive, double targetRange, double chaseStopDistance, double meleeRange, double placeRange) {
    public CombatOptions {
        targetRange = targetRange <= 0.0 ? 96.0 : targetRange;
        chaseStopDistance = chaseStopDistance <= 0.0 ? 4.2 : chaseStopDistance;
        meleeRange = meleeRange <= 0.0 ? 3.1 : meleeRange;
        placeRange = placeRange <= 0.0 ? 4.8 : placeRange;
    }
}

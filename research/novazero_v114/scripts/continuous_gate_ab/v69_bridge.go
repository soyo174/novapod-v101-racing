package main

func startRace(currentMap gameMap) game {
	globalCp = globalCp[:0]
	playerTimeout = [2]int{100, 100}
	endPasses = [4]int{}
	firstHundred = struct {
		turns         int
		passed        [4]int
		idle, maxIdle [2]int
	}{}

	laps := 3
	for i := 0; i < laps; i++ {
		globalCp = append(globalCp, currentMap...)
	}
	//add last checkpoint at the end
	globalCp = append(globalCp, currentMap[0])
	globalNumCp = len(globalCp)
	remainingLegs = make([]float64, globalNumCp)
	for i := globalNumCp - 2; i >= 0; i-- {
		remainingLegs[i] = remainingLegs[i+1] + distance(globalCp[i], globalCp[i+1])
	}
	var g game
	initialiseGame(&g, currentMap)

	return g
}
func countProgress(g game, turnCount int) {
	for i, pod := range g {
		endPasses[i] = pod.next - 1
		if pod.won {
			endPasses[i]++
		}
	}
	if turnCount < 100 {
		firstHundred.turns = turnCount + 1
		var progressed [2]bool
		for i := range g {
			passed := endPasses[i]
			if passed > firstHundred.passed[i] {
				progressed[i/2] = true
			}
			firstHundred.passed[i] = passed
		}
		for team := 0; team < 2; team++ {
			if progressed[team] {
				firstHundred.idle[team] = 0
			} else {
				firstHundred.idle[team]++
			}
			if firstHundred.idle[team] > firstHundred.maxIdle[team] {
				firstHundred.maxIdle[team] = firstHundred.idle[team]
			}
		}
	}

}

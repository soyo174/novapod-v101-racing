package main

import (
	"bufio"
	"math"
	"os"
	"os/exec"
	"strings"
	"testing"
)

func TestCheckpointBoundary(t *testing.T) {
	for _, tc := range []struct {
		name         string
		from, to, cp point
		want         byte
	}{
		{"official turn 167", point{4326, 6426}, point{4591, 7060}, point{4111, 7420}, 1},
		{"entry exactly at endpoint", point{7193, 4000}, point{8161, 4000}, point{8641, 4360}, 1},
		{"tangent within segment", point{8161, 4000}, point{9183, 4000}, point{8500, 4600}, 0},
		{"tangent at endpoint", point{9183, 4000}, point{10251, 4000}, point{10251, 4600}, 0},
		{"stationary on edge", point{0, 600}, point{0, 600}, point{}, 0},
		{"departing edge", point{600, 0}, point{650, 10}, point{}, 0},
		{"stationary inside", point{0, 599}, point{0, 599}, point{}, 1},
		{"crosses between endpoints", point{-800, 0}, point{800, 0}, point{}, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := cpCollide(tc.from, tc.to, tc.cp, cpRSQ); got != tc.want {
				t.Fatalf("pass = %d, want %d", got, tc.want)
			}
		})
	}
}

func TestSameTurnFinish(t *testing.T) {
	oldCP, oldCount, oldTimers := globalCp, globalNumCp, playerTimeout
	defer func() { globalCp, globalNumCp, playerTimeout = oldCP, oldCount, oldTimers }()
	globalNumCp = 2
	globalCp = gameMap{{}, {3000, 4500}}
	for _, tc := range []struct {
		seat1Thrust, want int
	}{
		{160, 0}, {200, drawWinner}, {650, 1},
	} {
		var g game
		for i, y := range []float64{5000, 4000} {
			p := &g[2*i]
			p.next = 1
			thrust := 200
			if i == 1 {
				thrust = tc.seat1Thrust
			}
			p.p = point{4275 - 993 - float64(thrust), y}
			p.checkCheckpoint(2*i, point{4275, y}, 0.25, 1)
			wantTime := 0.25 + 0.75*(1275-math.Sqrt(cpRSQ-500*500))/float64(993+thrust)
			if !p.won || math.Abs(p.finishTime-wantTime) > 1e-12 {
				t.Fatalf("pod %d: won=%t, entry %.12f, want %.12f", 2*i, p.won, p.finishTime, wantTime)
			}
		}
		if got := finishWinner(g, -1); got != tc.want {
			t.Errorf("seat 1 thrust %d: winner = %d, want %d", tc.seat1Thrust, got, tc.want)
		}
	}
}

func TestTurnLimitRanking(t *testing.T) {
	old := globalCp
	defer func() { globalCp = old }()
	globalCp = make(gameMap, 3)
	g := game{
		{next: 1, p: point{10, 0}}, {next: 1, p: point{20, 0}},
		{next: 1, p: point{10, 0}}, {next: 1, p: point{40, 0}},
	}
	if got := turnLimitWinner(g); got != drawWinner {
		t.Fatalf("equal leaders: winner = %d", got)
	}
	g[3] = object{next: 2, p: point{2000000, 0}}
	if got := turnLimitWinner(g); got != 1 {
		t.Fatalf("leader one checkpoint ahead: winner = %d", got)
	}
}

func TestCommandFormat(t *testing.T) {
	for _, tc := range []struct {
		line string
		want bool
	}{
		{"-7 100 0", true}, {"1 2 200 optional text", true},
		{"1 2 BOOST", true}, {"1 2 SHIELD", true},
		{"1 2 -5", false}, {"1 2 201", false}, {"1.5 2 200", false},
		{"NaN 2 200", false}, {"2 +Inf 0", false}, {"1 2", false},
	} {
		scanner := bufio.NewScanner(strings.NewReader(tc.line + "\n1 2 0\n"))
		if _, ok := getPlayerInput(0, scanner); ok != tc.want {
			t.Errorf("%q accepted = %v, want %v", tc.line, ok, tc.want)
		}
	}
}

func TestTimeoutWinner(t *testing.T) {
	for _, tc := range []struct {
		timers       [2]int
		exempt, want int
	}{
		{[2]int{1, 1}, -1, -1},
		{[2]int{0, 5}, -1, 1}, {[2]int{5, 0}, -1, 0},
		{[2]int{0, 0}, -1, drawWinner},
		{[2]int{0, 0}, 0, 0}, {[2]int{0, 0}, 1, 1},
	} {
		if got := checkpointTimeoutWinner(tc.timers, tc.exempt); got != tc.want {
			t.Errorf("timers %v, exempt %d: winner = %d, want %d", tc.timers, tc.exempt, got, tc.want)
		}
	}
}

func TestInvalidMap(t *testing.T) {
	for _, raw := range []string{"-1\n", "1\n0 0\n", "2\n0 0\n", "2\n0 0\nNaN 2\n", "2\n0 0\n0 0\n"} {
		if _, err := readMap(bufio.NewScanner(strings.NewReader(raw))); err == nil {
			t.Errorf("accepted invalid map %q", raw)
		}
	}
}

func TestFirstAimAfterTargetingOwnPosition(t *testing.T) {
	oldCP, oldCount, oldTimers := globalCp, globalNumCp, playerTimeout
	defer func() { globalCp, globalNumCp, playerTimeout = oldCP, oldCount, oldTimers }()
	globalCp = gameMap{{3000, 4500}, {14000, 4500}, {8000, 8000}}
	globalNumCp = len(globalCp)
	var g game
	initialiseGame(&g, globalCp)

	// Opening moves and observations from official game 928676868.
	var moves [4]playerMove
	for i := range g {
		moves[i] = playerMove{target: g[i].p}
	}
	applyTurn(&g, moves, 0)
	if got := g[0].angle * radToDeg; got != -1 {
		t.Fatalf("heading after targeting own position = %g, want -1", got)
	}
	for i := range g {
		moves[i] = playerMove{target: point{3000, g[i].p.y + 10000}, thrust: 200}
	}
	applyTurn(&g, moves, 1)
	if p := g[0]; p.p != (point{3000, 4200}) || p.s != (point{0, 170}) || p.angle*radToDeg != 90 {
		t.Fatalf("first aim produced position %v, velocity %v, heading %g", p.p, p.s, p.angle*radToDeg)
	}
}

func TestSeededMapProtocol(t *testing.T) {
	// Seed and map from the official replay archive.
	const seed = "77630035"
	const normal = "4\n9428 7212\n5948 4232\n14666 1391\n3469 7242\n"
	const legacy = "5\n13819 5073\n10671 2255\n7208 2149\n3628 5267\n8721 7432\n"
	start := "###Seed " + seed + "\n###Start 2\n"
	for _, tc := range []struct {
		name     string
		args     []string
		in, want string
	}{
		{"official grid", nil, start, "###Input 0\n3\n" + normal},
		{"legacy grid", []string{"-legacy-maps"}, start, "###Input 0\n3\n" + legacy},
		{"official map sizes", []string{"-map-sizes"}, seed + "\n164147418\n890991413\n", "4\n5\n6\n"},
		{"legacy map sizes", []string{"-map-sizes", "-legacy-maps"}, seed + "\n", "5\n"},
		{"explicit map", nil, "###Seed " + seed + "\n###Validate\n3\n3000 4500\n14000 4500\n8000 8000\n",
			"###Input 0\n3\n3\n3000 4500\n14000 4500\n8000 8000\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			exe, err := os.Executable()
			if err != nil {
				t.Fatal(err)
			}
			cmd := exec.Command(exe, append([]string{"-test.run=^TestRefereeProcess$", "--"}, tc.args...)...)
			cmd.Env = append(os.Environ(), "GO_REFEREE_TEST_PROCESS=1")
			cmd.Stdin = strings.NewReader(tc.in)
			stdout, err := cmd.Output()
			if err != nil {
				t.Fatal(err)
			}
			if !strings.HasPrefix(string(stdout), tc.want) {
				t.Fatalf("output = %q, want prefix %q", stdout, tc.want)
			}
		})
	}
}

func TestRefereeProcess(t *testing.T) {
	if os.Getenv("GO_REFEREE_TEST_PROCESS") != "1" {
		return
	}
	os.Args = append(os.Args[:1], os.Args[3:]...)
	main()
	os.Exit(0)
}

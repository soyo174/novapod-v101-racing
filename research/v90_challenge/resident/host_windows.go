// One worker owns one referee world. Both libraries receive the same pre-turn snapshot.
package main

import (
	"bufio"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"hash"
	"os"
	"path/filepath"
	"runtime"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

type observation [24]int32
type teamCommands [2][3]int32
type frame [4][3]int32
type request struct {
	Seed int64
	Bots [2]string
	Replay []frame
	Parallel bool
	Record bool
}
type result struct {
	Error string
	Map []int32
	Winner, Turns int
	Reason string
	FinalPasses, Passes100 [4]int
	Idle100 [2]int
	Measured int
	FirstMS, MaxMS, SumMS [2]float64
	WallMS float64
	Slow [2]bool
	StateSHA string
	Actions []frame
}
type strategy struct {
	reset, turn, end *syscall.Proc
}
var modules = map[string]*strategy{}

func module(name string) (*strategy,error) {
	if mod := modules[name]; mod != nil {return mod,nil}
	valid := map[string]bool{"v100":true,"v90_control":true,"direct":true,"native":true,"gain125":true}
	if !valid[name] {return nil,fmt.Errorf("unknown strategy %q",name)}
	exe,err := os.Executable()
	if err != nil {return nil,err}
	dll,err := syscall.LoadDLL(filepath.Join(filepath.Dir(exe),name+".dll"))
	if err != nil {return nil,err}
	reset,err := dll.FindProc("bot_reset"); if err != nil {return nil,err}
	turn,err := dll.FindProc("bot_turn"); if err != nil {return nil,err}
	end,err := dll.FindProc("bot_end"); if err != nil {return nil,err}
	mod := &strategy{reset,turn,end}
	modules[name] = mod
	return mod,nil
}

func (s *strategy) start(coords []int32) error {
	rc,_,_ := s.reset.Call(3,uintptr(len(coords)/2),uintptr(unsafe.Pointer(&coords[0])))
	runtime.KeepAlive(coords)
	if rc != 0 {return fmt.Errorf("bot_reset returned %d",rc)}
	return nil
}
type decision struct {
	commands teamCommands
	duration time.Duration
	rc uintptr
}
func (s *strategy) choose(obs *observation, d *decision) {
	start := time.Now()
	d.rc,_,_ = s.turn.Call(uintptr(unsafe.Pointer(&obs[0])),uintptr(unsafe.Pointer(&d.commands[0][0])))
	d.duration = time.Since(start)
	runtime.KeepAlive(obs)
	runtime.KeepAlive(d)
}
func publicState(g *game, seat, gates int) (o observation) {
	for i := 0; i < 4; i++ {
		p := &g[(2*seat+i)%4]
		row := o[6*i:]
		row[0], row[1] = int32(p.p.x), int32(p.p.y)
		row[2], row[3] = int32(p.s.x), int32(p.s.y)
		row[4], row[5] = int32(nativeAngle(p.angle,p.unoriented)), int32(p.next%gates)
	}
	return
}
func feedHash(h hash.Hash, obs *observation) {
	var data [96]byte
	for i, v := range obs {binary.LittleEndian.PutUint32(data[4*i:],uint32(v))}
	h.Write(data[:])
}
func applyCommands(g *game, f frame, tick int) (int,string,error) {
	var moves [4]playerMove
	for i,row := range f {
		m := &moves[i]
		m.target = point{float64(row[0]),float64(row[1])}
		switch p:=row[2]; {
		case p == -1: m.shield=true
		case p == -2: m.boost=true
		case p >= 0 && p <= 200: m.thrust=int(p)
		default: return -1,"",fmt.Errorf("illegal power %d",p)
		}
	}
	applyTurn(g,moves,tick)
	countProgress(*g,tick)
	if w:=checkpointTimeoutWinner(playerTimeout,-1); w >= 0 {return w,"checkpoint_timeout",nil}
	if w:=finishWinner(*g,-1); w >= 0 {return w,"finish",nil}
	if tick == 499 {return turnLimitWinner(*g),"turn_limit",nil}
	return -1,"",nil
}
func race(req request) (r result, err error) {
	start := time.Now()
	r.Winner = -1
	course := generateMap(req.Seed,false)
	g := startRace(course)
	for _,cp := range course {r.Map=append(r.Map,int32(cp.x),int32(cp.y))}
	var bots [2]*strategy
	if req.Replay == nil {
		if req.Bots[0] == req.Bots[1] {return r,fmt.Errorf("each seat needs an independent module")}
		for i,name:=range req.Bots {
			bots[i],err=module(name); if err != nil {return r,err}
			if err=bots[i].start(r.Map); err != nil {return r,err}
			defer bots[i].end.Call()
		}
	}
	h := sha256.New()
	for tick:=0; tick < 500; tick++ {
		states := [2]observation{publicState(&g,0,len(course)),publicState(&g,1,len(course))}
		for i:=range states {feedHash(h,&states[i])}
		var f frame
		if req.Replay != nil {
			if tick >= len(req.Replay) {return r,fmt.Errorf("replay exhausted at turn %d",tick)}
			f=req.Replay[tick]
		} else {
			var d [2]decision
			if req.Parallel {
				var group sync.WaitGroup
				group.Add(1)
				go func(){defer group.Done(); bots[1].choose(&states[1],&d[1])}()
				bots[0].choose(&states[0],&d[0])
				group.Wait()
			} else {
				for i,b:=range bots {b.choose(&states[i],&d[i])}
			}
			limit:=75*time.Millisecond
			if tick==0 {limit=time.Second}
			for i,reply:=range d {
				if reply.rc != 0 {return r,fmt.Errorf("bot %d returned %d",i,reply.rc)}
				ms:=float64(reply.duration)/float64(time.Millisecond)
				r.SumMS[i]+=ms
				if tick==0 {r.FirstMS[i]=ms} else if ms>r.MaxMS[i] {r.MaxMS[i]=ms}
				r.Slow[i]=reply.duration>limit
				copy(f[2*i:2*i+2],reply.commands[:])
			}
			if r.Slow[0] || r.Slow[1] {
				r.Reason="timeout"
				if r.Slow[0]!=r.Slow[1] {if r.Slow[0] {r.Winner=1} else {r.Winner=0}}
				break
			}
		}
		if req.Record {r.Actions=append(r.Actions,f)}
		r.Turns=tick+1
		r.Winner,r.Reason,err=applyCommands(&g,f,tick)
		if err!=nil {return r,err}
		if r.Reason!="" {break}
	}
	if req.Replay!=nil && len(req.Replay)!=r.Turns {return r,fmt.Errorf("replay has %d turns, referee used %d",len(req.Replay),r.Turns)}
	if r.Winner==drawWinner {r.Winner=-1}
	r.FinalPasses,r.Passes100,r.Idle100,r.Measured=endPasses,firstHundred.passed,firstHundred.maxIdle,firstHundred.turns
	r.StateSHA=hex.EncodeToString(h.Sum(nil))
	r.WallMS=float64(time.Since(start))/float64(time.Millisecond)
	return r,nil
}
func main() {
	scanner:=bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte,65536),1<<21)
	out:=json.NewEncoder(os.Stdout)
	for scanner.Scan() {
		var q request
		err:=json.Unmarshal(scanner.Bytes(),&q)
		var r result
		if err==nil {r,err=race(q)}
		if err!=nil {r.Error=err.Error()}
		if err=out.Encode(r); err!=nil {break}
	}
	if err:=scanner.Err();err!=nil {fmt.Fprintln(os.Stderr,err)}
}

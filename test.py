from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional
import random



@dataclass
class Block:
    u: int
    v: int
    travel_time: int

@dataclass
class Station:
    node: int
    platforms: int

@dataclass
class Train:
    tid: str
    route: List[int]
    start_time: int
    priority: int
    dwell_time: int = 1
    schedule: Dict[int, Dict[str,int]] = field(default_factory=dict)
    current_index: int = 0
    arr_actual: Dict[int,int] = field(default_factory=dict)
    dep_actual: Dict[int,int] = field(default_factory=dict)
    completed: bool = False

    def current_node(self): return self.route[self.current_index]
    def next_node(self): return self.route[self.current_index+1] if self.current_index+1 < len(self.route) else None

@dataclass
class MaintenanceWindow:
    block: Tuple[int,int]
    start: int
    end: int



class Section:
    def __init__(self, nodes: List[int], blocks: List[Block], stations: Dict[int, Station]):
        self.nodes = nodes
        self.blocks = {}
        for b in blocks:
            self.blocks[(b.u,b.v)] = b
            if (b.v,b.u) not in self.blocks:
                self.blocks[(b.v,b.u)] = Block(b.v,b.u,b.travel_time)
        self.stations = stations

    def has_block(self,u,v): return (u,v) in self.blocks
    def tt(self,u,v): return self.blocks[(u,v)].travel_time
    def platform_capacity(self,n): return self.stations.get(n,Station(n,1)).platforms



class RollingScheduler:
    def __init__(self, section: Section, trains: List[Train], horizon: int, maint: List[MaintenanceWindow]=None):
        self.section=section; self.trains=trains; self.horizon=horizon
        self.maint=maint or []
        self.block_occupancy={k:[] for k in self.section.blocks}
        self.node_holds={n:{} for n in self.section.nodes}
        self.waitlist={}
        self.conflicts_avoided=0

    def _is_maint_blocked(self,u,v,t0,t1):
        a,b=min(u,v),max(u,v)
        for mw in self.maint:
            aa,bb=min(mw.block),max(mw.block)
            if (aa,bb)==(a,b) and not (t1<mw.start or t0>mw.end): return True
        return False

    def _block_free(self,u,v,t0,t1):
        for key in [(u,v),(v,u)]:
            for (s,e,_) in self.block_occupancy[key]:
                if not (t1<s or t0>e): return False
        return not self._is_maint_blocked(u,v,t0,t1)

    def _reserve_block(self,tid,u,v,t0,t1):
        for key in [(u,v),(v,u)]:
            self.block_occupancy[key].append((t0,t1,tid))

    def _platform_free(self,node,t):
        cap=self.section.platform_capacity(node)
        return len(self.node_holds[node].get(t,[]))<cap

    def _reserve_platform(self,node,t,tid):
        self.node_holds[node].setdefault(t,[]).append(tid)

    def run(self,verbose=False):
        # naive planned schedule
        for tr in self.trains:
            for i,node in enumerate(tr.route):
                if i==0:
                    tr.schedule[node]={"arr":tr.start_time,"dep":tr.start_time}
                else:
                    prev=tr.route[i-1]; tt=self.section.tt(prev,node)
                    arr=tr.schedule[prev]["dep"]+tt
                    dep=arr+(tr.dwell_time if i<len(tr.route)-1 else 0)
                    tr.schedule[node]={"arr":arr,"dep":dep}

        for t in range(self.horizon+1):
            ready=[]
            for tr in self.trains:
                if tr.completed: continue
                node=tr.current_node()
                if tr.current_index==0 and t<tr.start_time: continue
                if not self._platform_free(node,t): continue
                if tr.next_node() is None:
                    tr.completed=True; tr.arr_actual.setdefault(node,t)
                    self._reserve_platform(node,t,tr.tid); continue
                if node not in tr.arr_actual: tr.arr_actual[node]=t
                if t>=max(tr.schedule[node]["dep"],tr.arr_actual[node]+tr.dwell_time): ready.append(tr)
                self._reserve_platform(node,t,tr.tid)

            if not ready: continue
            ready.sort(key=lambda tr:(tr.priority*1000 + max(0,t-tr.schedule[tr.current_node()]["dep"])),reverse=True)

            moved=[]
            for tr in ready:
                u,v=tr.current_node(),tr.next_node(); tt=self.section.tt(u,v)
                if self._block_free(u,v,t,t+tt-1):
                    self._reserve_block(tr.tid,u,v,t,t+tt-1)
                    tr.dep_actual[u]=t; tr.arr_actual[v]=t+tt; tr.current_index+=1
                    moved.append(f"{tr.tid} {u}->{v} ({t}-{t+tt-1})")
                    self._reserve_platform(v,t+tt,tr.tid)
                    if (u,v) in self.waitlist and tr.tid in self.waitlist[(u,v)]:
                        self.waitlist[(u,v)].remove(tr.tid)
                        if not self.waitlist[(u,v)]: del self.waitlist[(u,v)]
                else:
                    self.conflicts_avoided+=1
                    self.waitlist.setdefault((u,v),[]).append(tr.tid)

            if verbose:
                if moved: print(f"t={t:02d} MOVED: {moved}")
                if self.waitlist: print(f"t={t:02d} WAITLIST: {self.waitlist}")

        for tr in self.trains:
            if tr.current_index==len(tr.route)-1: tr.completed=True

    def results(self):
        timetables={}; total_delay=0; count=0; occ=0
        for tr in self.trains:
            rows=[]
            for node in tr.route:
                rows.append({"node":node,"arr_plan":tr.schedule[node]["arr"],"dep_plan":tr.schedule[node]["dep"],
                             "arr_act":tr.arr_actual.get(node), "dep_act":tr.dep_actual.get(node)})
            timetables[tr.tid]=rows
            term=tr.route[-1]
            if term in tr.arr_actual:
                total_delay+=max(0,tr.arr_actual[term]-tr.schedule[term]["arr"]); count+=1
        for key,occs in self.block_occupancy.items():
            if key[0]>key[1]: continue
            for (s,e,_) in occs: occ+=e-s+1
        util=occ/(len({tuple(sorted(k)) for k in self.block_occupancy})*(self.horizon+1))
        return {"timetables":timetables,"kpis":{"trains_completed":sum(tr.completed for tr in self.trains),
                "avg_terminal_delay":total_delay/count if count else None,"utilization":util,
                "conflicts_avoided":self.conflicts_avoided}}



def demo_section():
    return Section([0,1,2,3,4],
        [Block(0,1,3),Block(1,2,2),Block(2,3,3),Block(3,4,2)],
        {0:Station(0,2),2:Station(2,2),4:Station(4,2)})

def demo_trains():
    return [Train("EXP101",[0,1,2,3,4],0,3),
            Train("FRG201",[4,3,2,1,0],0,1),
            Train("LOC301",[0,1,2],2,2),
            Train("EXP102",[4,3,2],4,3)]

def demo_maintenance(): return [MaintenanceWindow((1,2),6,9)]



def fmt(x): return "-" if x is None else f"{x:02d}"
def print_results(res):
    print("\n=== KPIs ===")
    for k,v in res["kpis"].items(): print(f"{k:>20}: {v:.3f}" if isinstance(v,float) else f"{k:>20}: {v}")
    print("\n=== Timetables (plan vs actual) ===")
    for tid,rows in res["timetables"].items():
        print(f"\nTrain {tid}\nnode | arr_plan dep_plan | arr_act dep_act")
        for r in rows: print(f" {r['node']:>3} |   {fmt(r['arr_plan'])}      {fmt(r['dep_plan'])}   |   {fmt(r['arr_act'])}    {fmt(r['dep_act'])}")

def run_scenario(trains,maint,horizon,verbose):
    sched=RollingScheduler(demo_section(),trains,horizon,maint)
    print("\n--- Real-time updates ---")
    sched.run(verbose=verbose)
    res=sched.results(); print_results(res); return res



if __name__=="__main__":
    print("Rail Traffic DSS — Demo Scenario A (baseline)")
    run_scenario(demo_trains(),[],30,True)

    print("\n\nRail Traffic DSS — Demo Scenario B (with maintenance on block 1-2 @ t=6..9)")
    run_scenario(demo_trains(),demo_maintenance(),30,True)

    print("\n\nRail Traffic DSS — Demo Scenario C (downgrade EXP101 priority)")
    T=demo_trains(); T[0].priority=1
    run_scenario(T,[],30,True)

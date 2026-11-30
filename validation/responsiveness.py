import sys,time
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from stock_floater import ui,tray
ui.save_settings=lambda _:None
tray.notify=lambda *a:True
app=ui.StockFloaterApp(); app.render_rows({}); app.root.update()
original=app.root.update_idletasks
app.root.update_idletasks=lambda: (_ for _ in ()).throw(AssertionError('Nested idle processing in mouse handler'))
for i in range(1000):
 app.update_main_resize_cursor(SimpleNamespace(widget=app.canvas,x_root=app.root.winfo_x()+30,y_root=app.root.winfo_y()+50))
 app._move_root(80+i%40,80+i%30)
app.root.update_idletasks=original
app.root.update()
calls={'geometry':0,'lower':0}
g=app.backdrop.geometry; low=app.backdrop.lower
def geometry(*args):
 calls['geometry']+=1
 return g(*args)
def lower(*args):
 calls['lower']+=1
 return low(*args)
app.backdrop.geometry=geometry; app.backdrop.lower=lower
for _ in range(1000):
 app._sync_backdrop()
 app._sync_backdrop(SimpleNamespace(widget=app.canvas))
assert calls=={'geometry':0,'lower':0},calls
beats=[]; moves=[0]; start=time.monotonic()
def beat():
 beats.append(time.monotonic())
 app.root.after(10,beat)
def exercise():
 i=moves[0]; moves[0]+=1
 app._move_root(80+i%80,80+i%50)
 app._window_resize_start=(0,0,380,230,80,80,'se')
 app._on_window_resize(SimpleNamespace(x_root=i%80,y_root=i%50))
 app._window_resize_start=None
 if i<299: app.root.after(5,exercise)
 else: app.root.after(100,finish)
def finish():
 assert len(beats)>50,len(beats)
 gap=max(b-a for a,b in zip(beats,beats[1:]))
 assert gap<0.5,gap
 assert app.root.geometry()==app.backdrop.geometry(),(app.root.geometry(),app.backdrop.geometry())
 print('STRESS_PASSED moves=',moves[0],'heartbeat_count=',len(beats),'max_gap_ms=',round(gap*1000),'layer_updates=',calls)
 app.close()
app.root.after(10,beat);app.root.after(10,exercise);app.root.after(30000,lambda:(print('TIMEOUT',moves,calls,'beats',len(beats)),app.close()))
app.root.mainloop()
assert moves[0]==300,moves




"use strict";

// Local canvas renderer: no CDN or external chart service. Times are always WIB.
window.CrossTickChart = class {
  constructor(id, spread = false) {
    this.canvas = document.getElementById(id);
    this.spread = spread;
    this.tooltip = document.getElementById(spread ? "spreadTooltip" : "priceTooltip");
    this.readout = document.getElementById(spread ? "spreadReadout" : "priceReadout");
    this.toolbar = document.getElementById(spread ? "spreadTools" : "priceTools");
    this.view = null;
    this.mode = "candles";
    this.source = "binance";
    this.showSma = true;
    this.intervalChoice = "auto";
    this.pointer = null;
    this.pinned = false;
    this.clock = new Intl.DateTimeFormat("id-ID", { timeZone:"Asia/Jakarta", day:"2-digit", month:"short", hour:"2-digit", minute:"2-digit", second:"2-digit", hour12:false });
    this.money = new Intl.NumberFormat("en-US", { style:"currency", currency:"USD", minimumFractionDigits:2, maximumFractionDigits:2 });
    this.toolbar.addEventListener("click", event => {
      const button = event.target.closest("button"); if (!button) return;
      if (button.dataset.mode) { this.mode = button.dataset.mode; this.clearPointer(); }
      if (button.dataset.action === "sma") this.showSma = !this.showSma;
      if (button.dataset.action === "in") this.zoom(.65);
      if (button.dataset.action === "out") this.zoom(1.5);
      if (button.dataset.action === "left") this.pan(-.2);
      if (button.dataset.action === "right") this.pan(.2);
      if (button.dataset.action === "reset") { this.view = null; this.clearPointer(); }
      this.draw();
    });
    this.toolbar.querySelector("select")?.addEventListener("change", event => { this.source = event.target.value; this.clearPointer(); this.draw(); });
    this.toolbar.querySelector("#candleInterval")?.addEventListener("change", event => {
      this.intervalChoice = event.target.value; this.clearPointer(); this.prepareSeries(); this.draw();
    });
    this.canvas.addEventListener("wheel", event => {
      if (!this.plot || !this.spec?.points.length) return;
      event.preventDefault();
      const box = this.canvas.getBoundingClientRect();
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY)) this.pan(event.deltaX / this.plot.width);
      else this.zoom(Math.exp(Math.max(-1, Math.min(1, event.deltaY * .002))), (event.clientX - box.left - this.plot.x) / this.plot.timeWidth);
      this.draw();
    }, { passive:false });
    this.canvas.addEventListener("pointerdown", event => {
      if (event.button !== 0 || !this.plot) return;
      this.canvas.focus({ preventScroll:true });
      this.drag = { x:event.clientX, view:{...this.bounds()}, moved:false, pointerId:event.pointerId };
      this.canvas.setPointerCapture(event.pointerId);
    });
    this.canvas.addEventListener("pointermove", event => {
      if (!this.plot) return;
      if (this.drag && event.pointerId === this.drag.pointerId) {
        const delta = event.clientX - this.drag.x;
        if (Math.abs(delta) > 4) this.drag.moved = true;
        if (this.drag.moved) {
          const shift = -delta / this.plot.timeWidth * (this.drag.view.end - this.drag.view.start);
          this.view = this.clamp({ start:this.drag.view.start + shift, end:this.drag.view.end + shift });
          this.clearPointer();
        }
      }
      if (!this.pinned && !this.drag?.moved) this.pointer = { x:event.clientX - this.canvas.getBoundingClientRect().left };
      this.draw();
    });
    this.canvas.addEventListener("pointerup", event => {
      if (!this.drag || event.pointerId !== this.drag.pointerId) return;
      if (!this.drag.moved) { this.pinned = !this.pinned; this.pointer = { x:event.clientX - this.canvas.getBoundingClientRect().left }; }
      this.drag = null;
      if (this.canvas.hasPointerCapture(event.pointerId)) this.canvas.releasePointerCapture(event.pointerId);
      this.draw();
    });
    this.canvas.addEventListener("pointercancel", () => { this.drag = null; this.clearPointer(); this.draw(); });
    this.canvas.addEventListener("lostpointercapture", () => { this.drag = null; });
    this.canvas.addEventListener("pointerleave", () => { if (!this.pinned && !this.drag) { this.clearPointer(); this.draw(); } });
    this.canvas.addEventListener("keydown", event => {
      if (!["ArrowLeft","ArrowRight","+","=","-","Home","End","Escape"].includes(event.key) || !this.spec) return;
      event.preventDefault();
      if (["+","="].includes(event.key)) this.zoom(.65);
      else if (event.key === "-") this.zoom(1.5);
      else if (event.key === "Home" || event.key === "End") { this.view = null; this.clearPointer(); }
      else if (event.key === "Escape") this.clearPointer();
      else if (event.shiftKey) this.pan(event.key === "ArrowLeft" ? -.2 : .2);
      else {
        const points = this.visiblePoints();
        const old = points.findIndex(p => p.timestamp === this.pointer?.timestamp);
        const index = Math.max(0, Math.min(points.length - 1, old < 0 ? points.length - 1 : old + (event.key === "ArrowLeft" ? -1 : 1)));
        if (points[index]) { this.pointer = { timestamp:points[index].timestamp }; this.pinned = true; }
      }
      this.draw();
    });
  }
  clearPointer() { this.pointer = null; this.pinned = false; this.tooltip.hidden = true; }
  render(spec) {
    if (this.spec?.key !== spec.key) { this.view = null; this.clearPointer(); }
    this.spec = spec;
    this.prepareSeries();
    if (this.view) this.view = this.clamp(this.view);
    this.draw();
  }
  prepareSeries() {
    if (!this.spec || this.spread) return;
    const base = this.spec.bucket;
    const options = this.toolbar.querySelectorAll("#candleInterval option");
    options.forEach(option => { option.disabled = option.value !== "auto" && (+option.value < base || +option.value % base !== 0); });
    if (this.intervalChoice !== "auto" && (+this.intervalChoice < base || +this.intervalChoice % base !== 0)) {
      this.intervalChoice = "auto"; this.toolbar.querySelector("#candleInterval").value = "auto";
    }
    const interval = this.intervalChoice === "auto"
      ? [5,15,30,60,120,300,600,900,1800].find(n => n >= Math.max(base, this.spec.minutes * 60 / 90) && n % base === 0) || base
      : +this.intervalChoice;
    if (this.cachedPoints === this.spec.points && this.interval === interval) return;
    this.interval = interval; this.cachedPoints = this.spec.points;
    const buckets = new Map();
    // Aggregate recorded OHLC buckets; never interpolate missing candles or volume.
    for (const point of this.spec.points) {
      const timestamp = Math.floor(point.timestamp / (interval * 1000)) * interval * 1000;
      if (!buckets.has(timestamp)) buckets.set(timestamp, { timestamp });
      const bucket = buckets.get(timestamp);
      for (const source of ["binance", "coinbase"]) {
        const next = point[source + "Candle"]; if (!next) continue;
        const key = source + "Candle", current = bucket[key];
        if (!current) bucket[key] = {...next, timestamp};
        else { current.high = Math.max(current.high, next.high); current.low = Math.min(current.low, next.low); current.close = next.close; current.quantity += next.quantity; current.samples += next.samples; }
        bucket[source] = bucket[key].close;
      }
    }
    this.candlePoints = [...buckets.values()].sort((a,b) => a.timestamp - b.timestamp);
  }
  points() { return !this.spread && this.mode === "candles" ? this.candlePoints || [] : this.spec?.points || []; }
  fullBounds() { const end = Math.max(this.spec?.now || Date.now(), this.spec?.points.at(-1)?.timestamp || 0); return { start:end - (this.spec?.minutes || 60) * 60000, end }; }
  bounds() { return this.view || this.fullBounds(); }
  clamp(view) {
    const full = this.fullBounds(), duration = Math.min(full.end - full.start, view.end - view.start);
    const start = Math.max(full.start, Math.min(view.start, full.end - duration));
    return { start, end:start + duration };
  }
  zoom(factor, anchor = .5) {
    if (!this.spec?.points.length) return;
    const view = this.bounds(), full = this.fullBounds();
    const duration = Math.min(full.end-full.start, Math.max((this.mode === "candles" && !this.spread ? this.interval : this.spec.bucket) * 1000 * 8, (view.end - view.start) * factor));
    anchor = Math.max(0, Math.min(1, anchor));
    const time = view.start + (view.end - view.start) * anchor;
    this.view = this.clamp({ start:time - duration * anchor, end:time + duration * (1-anchor) });
    this.clearPointer();
  }
  pan(fraction) {
    if (!this.spec?.points.length) return;
    const view = this.bounds(), shift = (view.end-view.start) * fraction;
    this.view = this.clamp({ start:view.start+shift, end:view.end+shift }); this.clearPointer();
  }
  visiblePoints() { const v = this.bounds(); return this.points().filter(p => p.timestamp >= v.start && p.timestamp <= v.end && (this.spread || this.mode === "line" || p[this.source + "Candle"])); }
  draw() {
    if (!this.spec) return;
    const canvas = this.canvas, box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const ratio = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(box.width*ratio) || canvas.height !== Math.round(box.height*ratio)) { canvas.width=Math.round(box.width*ratio);canvas.height=Math.round(box.height*ratio); }
    const ctx=canvas.getContext("2d"), width=box.width, height=box.height;
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,width,height);
    ctx.fillStyle="#090c11";ctx.fillRect(0,0,width,height);
    const candleMode=!this.spread && this.mode==="candles", view=this.bounds(), points=this.visiblePoints();
    const top=this.spread?14:width<500?106:74;
    const available=height-top-30;
    const plot=this.plot={x:8,y:top,width:width-(width<500?83:101),height:available*(candleMode ? 0.77 : 1)};
    plot.timeWidth=plot.width*.94;
    if (plot.width<1 || plot.height<1) return;
    const x=time=>plot.x+(time-view.start)/(view.end-view.start)*plot.timeWidth;
    const sma=new Map(), rolling=[];
    let sum=0, previousTime=null;
    if (candleMode) for (const p of this.points()) {
      const c=p[this.source+"Candle"];
      if (!c || (previousTime!==null && p.timestamp-previousTime>this.interval*1500)) { rolling.length=0;sum=0; }
      previousTime=p.timestamp;if(!c) continue;
      rolling.push(c.close);sum+=c.close;if(rolling.length>20) sum-=rolling.shift();
      if(rolling.length===20) sma.set(p.timestamp,sum/20);
    }
    const values=points.flatMap(p=>this.spread?[p.diff_pct]:candleMode?[p[this.source+"Candle"]?.low,p[this.source+"Candle"]?.high,...(this.showSma?[sma.get(p.timestamp)]:[])]:[p.binance,p.coinbase]).filter(Number.isFinite);
    if(this.spread) values.push(this.spec.threshold,-this.spec.threshold,0);
    let low=values.length?Math.min(...values):0, high=values.length?Math.max(...values):1;
    const padding=Math.max((high-low)*.12,this.spread ? .01 : Math.abs(high)*.00003,.0001);low-=padding;high+=padding;
    const y=value=>plot.y+plot.height-(value-low)/(high-low)*plot.height;
    const price=value=>Number.isFinite(value)?this.money.format(value):"—";
    const axisPrice=new Intl.NumberFormat("en-US", {minimumFractionDigits:2,maximumFractionDigits:high-low<1?4:2});
    const format=value=>this.spread?`${value.toFixed(3)}%`:axisPrice.format(value);
    ctx.font="12px 'Segoe UI',sans-serif";ctx.textBaseline="middle";ctx.lineWidth=1;
    for(let i=0;i<=5;i++) {
      const value=low+(high-low)*i/5,py=y(value);
      ctx.strokeStyle="#1a2330";ctx.beginPath();ctx.moveTo(plot.x,py);ctx.lineTo(plot.x+plot.width,py);ctx.stroke();
      ctx.fillStyle="#778399";ctx.textAlign="left";ctx.fillText(format(value),plot.x+plot.width+9,py);
    }
    const labelCount=width<500?3:6;
    for(let i=0;i<labelCount;i++) {
      const time=view.start+(view.end-view.start)*i/(labelCount-1),px=x(time);
      ctx.strokeStyle="#1a2330";ctx.beginPath();ctx.moveTo(px,0);ctx.lineTo(px,height-28);ctx.stroke();
      ctx.textAlign=i===0?"left":i===labelCount-1?"right":"center";ctx.fillStyle="#778399";
      const stamp=this.clock.format(new Date(time));
      ctx.fillText(view.end-view.start<43200000?stamp.split(", ").at(-1):stamp,px,height-12);
    }
    if(!this.spread) {
      ctx.save();ctx.fillStyle="#e7eef906";ctx.textAlign="center";ctx.font=`700 ${Math.min(100,plot.width*.14)}px 'Segoe UI',sans-serif`;
      ctx.fillText(this.spec.symbol,plot.x+plot.width/2,plot.y+plot.height*.48);ctx.restore();
    }
    const volumeTop=plot.y+plot.height+14, volumeHeight=Math.max(0,height-30-volumeTop);
    ctx.save();ctx.beginPath();ctx.rect(plot.x,plot.y,plot.width,height-plot.y-28);ctx.clip();
    if(this.spread) {
      ctx.strokeStyle="#b99b5f";ctx.setLineDash([4,5]);
      for(const threshold of [this.spec.threshold,-this.spec.threshold]) {ctx.beginPath();ctx.moveTo(plot.x,y(threshold));ctx.lineTo(plot.x+plot.width,y(threshold));ctx.stroke();}ctx.setLineDash([]);
    }
    if(candleMode) {
      const body=Math.max(1,Math.min(22,this.interval*1000/(view.end-view.start)*plot.timeWidth*.68));
      const maxVolume=Math.max(0,...points.map(p=>p[this.source+"Candle"]?.quantity || 0));
      ctx.strokeStyle="#242d39";ctx.beginPath();ctx.moveTo(plot.x,volumeTop-7);ctx.lineTo(plot.x+plot.width,volumeTop-7);ctx.stroke();
      for(const p of points) {
        const c=p[this.source+"Candle"];if(!c || ![c.open,c.high,c.low,c.close].every(Number.isFinite)) continue;
        const px=x(p.timestamp), up=c.close>=c.open;
        ctx.strokeStyle=ctx.fillStyle=up?"#18ce99":"#ff4c70";ctx.lineWidth=1;
        ctx.beginPath();ctx.moveTo(px,y(c.high));ctx.lineTo(px,y(c.low));ctx.stroke();
        ctx.fillRect(px-body/2,Math.min(y(c.open),y(c.close)),body,Math.max(1,Math.abs(y(c.open)-y(c.close))));
        const bar=maxVolume>0?c.quantity/maxVolume*volumeHeight:0;
        ctx.fillStyle=up?"#18ce9938":"#ff4c7038";ctx.fillRect(px-body/2,volumeTop+volumeHeight-bar,body,bar);
      }
      if(this.showSma) {
        ctx.beginPath();let connected=false,lastTime=0;
        for(const p of this.points()) {
          if(p.timestamp<view.start-this.interval*1000 || p.timestamp>view.end) continue;
          const average=sma.get(p.timestamp);if(average===undefined){connected=false;continue;}
          if(!connected || p.timestamp-lastTime>this.interval*1500)ctx.moveTo(x(p.timestamp),y(average));else ctx.lineTo(x(p.timestamp),y(average));
          connected=true;lastTime=p.timestamp;
        }
        ctx.strokeStyle="#8272ff";ctx.lineWidth=2;ctx.stroke();
      }
    } else {
      for(const series of this.spread?["diff_pct"]:["binance","coinbase"]) {
        ctx.beginPath();let previous=null;
        for(const p of this.spec.points) {
          if(p.timestamp<view.start-this.spec.bucket*1000 || p.timestamp>view.end+this.spec.bucket*1000)continue;
          if(!Number.isFinite(p[series])){previous=null;continue;}
          if(!previous || p.timestamp-previous.timestamp>this.spec.bucket*3000)ctx.moveTo(x(p.timestamp),y(p[series]));else ctx.lineTo(x(p.timestamp),y(p[series]));previous=p;
        }
        ctx.strokeStyle=series==="coinbase"?"#82a1ff":"#21d6a1";ctx.lineWidth=1.5;ctx.stroke();
      }
    }
    let selected=points.at(-1);
    this.tooltip.hidden=true;
    if(this.pointer && points.length) {
      const target=this.pointer.timestamp??view.start+(this.pointer.x-plot.x)/plot.timeWidth*(view.end-view.start);
      selected=points.reduce((a,b)=>Math.abs(b.timestamp-target)<Math.abs(a.timestamp-target)?b:a);
      const p=selected,c=p[this.source+"Candle"],px=x(p.timestamp);
      if(this.pinned)this.pointer={timestamp:p.timestamp};
      ctx.strokeStyle="#7f8b9d";ctx.lineWidth=1;ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(px,plot.y);ctx.lineTo(px,height-28);ctx.stroke();
      const value=this.spread?p.diff_pct:candleMode?c?.close:p.binance;
      if(Number.isFinite(value)){ctx.beginPath();ctx.moveTo(plot.x,y(value));ctx.lineTo(plot.x+plot.width,y(value));ctx.stroke();}ctx.setLineDash([]);
      const rows=[this.clock.format(new Date(p.timestamp))+" WIB"+(this.pinned?" · terkunci":"")];
      if(this.spread)rows.push(`Selisih ${format(p.diff_pct)}`);
      else if(candleMode && c)rows.push(`${this.source==="binance"?"Binance":"Coinbase"} · ${this.spec.symbol}`,`Open  ${price(c.open)}`,`High  ${price(c.high)}`,`Low   ${price(c.low)}`,`Close ${price(c.close)}`,`Volume ${Number(c.quantity).toLocaleString("id-ID",{maximumFractionDigits:6})} ${this.spec.symbol}`,`SMA 20 ${price(sma.get(p.timestamp))}`,`${c.samples} tick tersimpan`);
      else for(const source of ["binance","coinbase"])rows.push(`${source==="binance"?"Binance":"Coinbase"} ${price(p[source])}`);
      this.tooltip.replaceChildren(...rows.map((row,i)=>{const el=document.createElement(i?"span":"strong");el.textContent=row;return el;}));this.tooltip.hidden=false;
      // Put details on the other side of the crosshair to keep the selected candle visible.
      this.tooltip.style.left=Math.max(4,Math.min(width-this.tooltip.offsetWidth-4,px>plot.width*.55?px-this.tooltip.offsetWidth-16:px+16))+"px";
      if(this.spread)this.readout.textContent=rows.join(" · ");
    } else if(this.spread)this.readout.textContent=points.length?"Arahkan kursor untuk memeriksa selisih":"Belum ada data pada bagian waktu ini";
    const last=this.points().at(-1),lastCandle=last?.[this.source+"Candle"];
    let lastMarker=null;
    if(candleMode && lastCandle && last.timestamp>=view.start && last.timestamp<=view.end) {
      const py=y(lastCandle.close),color=lastCandle.close>=lastCandle.open?"#18ce99":"#ff4c70";
      ctx.strokeStyle=color;ctx.lineWidth=1;ctx.setLineDash([5,5]);ctx.beginPath();ctx.moveTo(plot.x,py);ctx.lineTo(plot.x+plot.width,py);ctx.stroke();ctx.setLineDash([]);
      ctx.fillStyle=color;ctx.beginPath();ctx.arc(x(last.timestamp),py,3,0,Math.PI*2);ctx.fill();lastMarker={py,color,value:lastCandle.close};
    }
    ctx.restore();
    if(lastMarker) {
      const {py,color,value}=lastMarker;
      ctx.fillStyle=color;ctx.fillRect(plot.x+plot.width+2,py-17,width-plot.x-plot.width-4,34);
      ctx.fillStyle="#071410";ctx.textAlign="center";ctx.font="600 12px 'Segoe UI',sans-serif";
      ctx.fillText(value.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}),plot.x+plot.width+(width-plot.x-plot.width)/2,py-4);
      ctx.font="10px 'Segoe UI',sans-serif";ctx.fillText("Close terakhir",plot.x+plot.width+(width-plot.x-plot.width)/2,py+9);
    }
    if(!this.spread) {
      const c=selected?.[this.source+"Candle"], interval=this.interval<60?`${this.interval}s`:`${this.interval/60}m`;
      const heading=document.createElement("div");heading.className="candle-heading";
      const title=document.createElement("strong");title.textContent=`${this.spec.symbol} · ${candleMode?interval:"Garis"} · ${candleMode?(this.source==="binance"?"BINANCE":"COINBASE"):"BINANCE / COINBASE"}`;heading.append(title);
      const ohlc=document.createElement("span");ohlc.className="ohlc-values";
      if(candleMode && c) {
        ohlc.classList.toggle("down",c.close<c.open);ohlc.textContent=`O ${price(c.open)}   H ${price(c.high)}   L ${price(c.low)}   C ${price(c.close)}`;
        ohlc.setAttribute("aria-label","OHLC candle");
      } else ohlc.textContent=selected?`Binance ${price(selected.binance)} · Coinbase ${price(selected.coinbase)}`:"Menunggu data";
      heading.append(ohlc);
      const indicators=document.createElement("div");indicators.className="candle-indicators";
      const average=document.createElement("span");average.className="sma-value";
      average.textContent=candleMode?`SMA 20 ${this.showSma?(sma.has(selected?.timestamp)?price(sma.get(selected.timestamp)):"menunggu 20 candle"):"nonaktif"}`:"Harga rata-rata per interval";
      const volume=document.createElement("span");volume.textContent=candleMode?`VOL ${c?Number(c.quantity).toLocaleString("id-ID",{maximumFractionDigits:4}):"—"} ${this.spec.symbol}`:"";
      const time=document.createElement("span");time.textContent=selected?this.clock.format(new Date(selected.timestamp))+" WIB"+(this.pinned?" · terkunci":""):"Belum ada data pada bagian waktu ini";
      indicators.append(average,volume,time);this.readout.replaceChildren(heading,indicators);
      this.readout.dataset.sma=String(sma.get(selected?.timestamp)??"");this.readout.dataset.volume=String(c?.quantity??"");
      this.toolbar.querySelector("[data-action=sma]").setAttribute("aria-pressed",String(this.showSma));
      this.toolbar.querySelector("[data-action=sma]").disabled=!candleMode;
      this.toolbar.querySelector("#candleInterval").disabled=!candleMode;
    }
    this.toolbar.querySelectorAll("[data-mode]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.mode===this.mode)));
    this.toolbar.querySelector("[data-action=reset]").textContent=this.view?"Reset / Live":"Live";
    this.toolbar.querySelector("[data-action=reset]").setAttribute("aria-pressed",String(!this.view));
    canvas.dataset.viewStart=String(view.start);canvas.dataset.viewEnd=String(view.end);canvas.dataset.mode=candleMode?"candles":"line";canvas.dataset.source=this.source;canvas.dataset.candleInterval=String(this.interval||this.spec.bucket);
  }
};

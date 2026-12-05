/* Offline regression for the SDK's hidden-container measurement lifecycle. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/original-kakao.js'),'utf8');

function fixture(initialView='find',rooms=[],clustering=false){
  const classes=new Set(),events={},frames=[],maps=[],mutations=[],sizes=[];
  let view=initialView,width=800,height=650;const listeners=new WeakMap(),clusters=[];
  const boxes={};
  for(const name of ['find','neighbor']){
    boxes['.map-'+name]={name,zoom:[{},{}],prepend(canvas){this.canvas=canvas;canvas.parent=this;},
      querySelector(){return this.canvas;},querySelectorAll(){return this.zoom;}};
  }
  const outputs={'#pop-sub':{},'#pop-text':{}};
  const document={
    body:{classList:{add:c=>classes.add(c),remove:c=>classes.delete(c)}},
    querySelector:s=>boxes[s]||outputs[s],querySelectorAll:()=>[],
    createElement(tag){
      if(tag==='script')return {};
      return {style:{},append(){},get clientWidth(){return this.getClientRects().length?width:0;},
        get clientHeight(){return this.getClientRects().length?height:0;},
        getClientRects(){return classes.has('kakao-on')&&this.parent?.name===(view==='find'?'find':'neighbor')?[{}]:[];}};
    },
    head:{append(script){script.onload();}}
  };
  class Map{
    constructor(canvas,options){this.canvas=canvas;this.center=options.center;this.level=options.level;
      this.initialWidth=canvas.clientWidth;this.layouts=0;maps.push(this);}
    getCenter(){return this.center;}
    getLevel(){return this.level;}
    setLevel(level){this.level=level;listeners.get(this)?.zoom_changed?.();}
    setCenter(center){this.center=center;}
    setBounds(bounds){(this.boundsWidths||=[]).push(this.canvas.clientWidth);}
    relayout(){this.layouts++;this.measuredWidth=this.canvas.clientWidth;this.measuredHeight=this.canvas.clientHeight;}
  }
  const context={document,OriginalMap:{rooms,selected:null},KAKAO_MAP_KEY:'test-public-key',
    kakao:{maps:{Map,CustomOverlay:class{setMap(){}},Marker:class{constructor(options){this.options=options;}},
      MarkerClusterer:clustering?class{constructor(){this.markers=[];clusters.push(this);}clear(){this.markers=[];}addMarkers(markers){this.markers.push(...markers);}}:undefined,
      event:{addListener(target,event,callback){const events=listeners.get(target)||{};events[event]=callback;listeners.set(target,events);}},
      LatLng:class{constructor(lat,lng){this.lat=lat;this.lng=lng;}},LatLngBounds:class{extend(){}},
      load:fn=>fn(),services:{Places:class{}}}},
    addEventListener:(name,fn)=>{(events[name]||=[]).push(fn);},
    requestAnimationFrame:fn=>{frames.push(fn);return frames.length;},
    MutationObserver:class{constructor(fn){mutations.push(fn);}observe(){}},
    ResizeObserver:class{constructor(fn){sizes.push(fn);}observe(){}},
  };
  context.window=context;vm.runInNewContext(source,context);
  return {maps,frames,clusters,api:context.OriginalMap,flush(){while(frames.length)frames.shift()();},
    resize(w,h){(events.resize||[]).forEach(fn=>fn());width=w;height=h;sizes.forEach(fn=>fn());},
    show(next){view=next;mutations.forEach(fn=>fn());sizes.forEach(fn=>fn());}};
}

test('visible map is measured after the original canvas visibility rule is enabled',()=>{
  const f=fixture();assert.equal(f.maps.length,2);
  assert.equal(f.maps[0].initialWidth,800,'SDK must not construct the visible map at width zero');
  f.flush();assert.equal(f.maps[0].measuredWidth,800);assert.equal(f.maps[0].measuredHeight,650);
  assert.equal(f.maps[1].layouts,0,'hidden tab must not be relaid out to zero');
});

test('zooming out clusters only current valid results without resetting user zoom',()=>{
  const rooms=[{room_id:'a',title:'A',latitude:37.55,longitude:126.94,monthly_rent:500000,deposit:5000000},
               {room_id:'b',title:'B',latitude:37.56,longitude:126.95,monthly_rent:600000,deposit:5000000},
               {room_id:'c',title:'C',latitude:null,longitude:null}];
  const f=fixture('find',rooms,true);f.flush();assert.equal(f.clusters[0].markers.length,0);
  f.maps[0].setLevel(7);assert.equal(f.clusters[0].markers.length,2);assert.equal(f.maps[0].getLevel(),7);
  assert.equal(f.maps[0].boundsWidths.length,1,'zoom events must not fit bounds again');
  f.api.rooms=[rooms[1]];f.api.resultsChanged();assert.equal(f.clusters[0].markers.length,1);
  assert.equal(f.clusters[0].markers[0].options.title,'B');
  f.maps[0].setLevel(4);assert.equal(f.clusters[0].markers.length,0);
});

test('switching tabs remeasures the newly visible map and preserves its center',()=>{
  const f=fixture();f.flush();const center={lat:37.57,lng:126.93};f.maps[1].setCenter(center);
  f.show('map');f.flush();assert.equal(f.maps[1].measuredWidth,800);
  assert.equal(f.maps[1].getCenter(),center);
  const layouts=f.maps[1].layouts;f.show('find');f.flush();assert.equal(f.maps[1].layouts,layouts);
});

test('window and container changes are batched after the new dimensions are applied',()=>{
  const f=fixture();f.flush();const center={lat:37.56,lng:126.94};f.maps[0].setCenter(center);
  f.resize(1200,900);f.resize(1400,950);assert.equal(f.frames.length,1);
  f.flush();assert.equal(f.maps[0].measuredWidth,1400);assert.equal(f.maps[0].measuredHeight,950);
  assert.equal(f.maps[0].getCenter(),center);
});

test('starting on nearby view defers room bounds until the room map has real dimensions',()=>{
  const rooms=[{room_id:'a',latitude:37.55,longitude:126.94,monthly_rent:500000,deposit:5000000},
               {room_id:'b',latitude:37.56,longitude:126.95,monthly_rent:600000,deposit:5000000}];
  const f=fixture('map',rooms);f.flush();
  assert.equal(f.maps[0].boundsWidths,undefined,'hidden canvas must not determine map zoom');
  f.show('find');f.flush();assert.deepEqual(f.maps[0].boundsWidths,[800]);
  f.resize(1200,900);f.flush();assert.deepEqual(f.maps[0].boundsWidths,[800],'resize preserves user zoom after initial fit');
});

"""生成在编辑器里执行的 JS 片段（字符串模板）。

坐标系与接法复用 cli-test3 已验证的最小 TIA：
  U1 OPA2134 置 (200,200)；R1 (120,210) rot90；C1 (100,210) rot0（一次放到位）。
  引脚（由 U1 detail 读回）：OUTA(150,215) -INA(150,205) +INA(150,195) V-(150,185)；
  右侧 +INB(250,185) -INB(250,195) OUTB(250,205) V+(250,215)。
  R1/C1 引脚：(x,190)/(x,230)。
  去耦（优化 3）：C2 (300,215)、C3 (150,140)，均为 100nF 0603，纵向校验后按
  js_wire_decoupling 接法连线（C2 跨 +5V/GND，C3 跨 -5V/GND）。
"""
import json


def _js(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def js_probe_project():
    return """
await eda.dmt_Project.waitForReady();
const s = await eda.dmt_Schematic.getAllSchematicsInfo().catch(e=>'ERR:'+e.message);
const b = await eda.dmt_Board.getAllBoardsInfo().catch(e=>'ERR:'+e.message);
const p = await eda.dmt_Schematic.getAllSchematicPagesInfo().catch(e=>'ERR:'+e.message);
const _str = x => { const j = JSON.stringify(x); return j ? j.slice(0,4000) : 'null'; };
return {schematics: _str(s), boards: _str(b), pages: _str(p)};
"""


def js_create_project(name: str):
    return f"""
const projectUuid = await eda.dmt_Project.createProject({_js(name)}, {_js(name)},
  undefined, undefined, 'EChem Front-End Agent 案例工程', undefined, 'eprj3');
await eda.dmt_Project.waitForReady();
return {{projectUuid}};
"""


def js_create_page(sch_uuid: str):
    return f"""
await eda.dmt_Project.waitForReady();
const pageUuid = await eda.dmt_Schematic.createSchematicPage({_js(sch_uuid)});
await eda.dmt_Project.waitForReady();
const info = await eda.dmt_Schematic.getSchematicPageInfo(pageUuid);
return {{pageUuid, name: info.name, parent: info.parentSchematicUuid}};
"""


def js_search(keyword: str, n: int = 5):
    return f"""
const r = await eda.lib_Device.search({_js(keyword)}, undefined, undefined, undefined, {n}, 1);
return r.map(x=>({{name:x.name, uuid:x.uuid, libraryUuid:x.libraryUuid,
  supplierId:(x.otherProperty&&x.otherProperty.supplierId)||x.supplierId||null,
  footprint:x.footprint&&x.footprint.name}}));
"""


def js_place(project_id, library_uuid, name, x, y, designator, rotation=0):
    return f"""
const r = await eda.sch_SourcePrimitiveComponent.add({{projectId:{_js(project_id)},
  schematicName:'Schematic1', pageName:'P2', libraryUuid:{_js(library_uuid)},
  name:{_js(name)}, x:{x}, y:{y}, designator:{_js(designator)}, rotation:{rotation}}});
await eda.sch_SourceDocument.waitForPersistReady({{projectId:{_js(project_id)}}}).catch(e=>{{}});
return r;
"""


def js_remove_component(project_id, primitive_id):
    return f"""
return await eda.sch_SourcePrimitiveComponent.remove({{projectId:{_js(project_id)},
  schematicName:'Schematic1', pageName:'P2', primitiveId:{_js(primitive_id)}}});
"""


def js_detail(project_id, designator):
    return f"""
const d = await eda.sch_SourcePrimitiveComponent.get({{projectId:{_js(project_id)},
  schematicName:'Schematic1', pageName:'P2', designator:{_js(designator)}}});
return JSON.stringify(d).slice(0,6000);
"""


def js_wire_tia(project_id, include_c1=True):
    """include_c1=False 时不连 C1 的两根线（案例 2 埋坑：反馈电容缺失）。"""
    c1_wires = "" if not include_c1 else """
out.w2  = await wire([[120,180],[100,180],[100,190]], 'IN');
out.w4  = await wire([[120,240],[100,240],[100,230]], 'OUT');"""
    return f"""
const P = {{projectId:{_js(project_id)}, schematicName:'Schematic1', pageName:'P2'}};
async function wire(line, net){{
  try {{ const r = await eda.sch_SourcePrimitiveWire.add({{...P, line, net}}); return {{ok:true, id:r&&r.value&&r.value.primitiveId}}; }}
  catch(e){{ return {{ok:false, err:e.message}}; }}
}}
const out = {{}};
out.w1a = await wire([[150,205],[130,205],[130,180],[120,180]], 'IN');
out.w1b = await wire([[120,180],[120,190]], 'IN');{c1_wires}
out.w3a = await wire([[150,215],[130,215],[130,240],[120,240]], 'OUT');
out.w3b = await wire([[120,240],[120,230]], 'OUT');
await eda.sch_SourceDocument.waitForPersistReady({{projectId:{_js(project_id)}}}).catch(e=>{{out.persistErr=e.message;}});
return out;
"""


def js_wire_decoupling(project_id, c2_pins, c3_pins):
    """去耦电容连线（优化 3）。c2_pins/c3_pins 为 (x_top, y_top, x_bot, y_bot)，
    即引脚纵向校验通过后读回的真实引脚坐标（上 pin 为 y 较小者，无极性不分 1/2）。

    布局（与 generate.py 顶部坐标系一致，U1 在 (200,200)）：
      C2 在 (300,215)，上 pin → +5V（经 (300,215)→(265,215) 接 +5V 网络符号），
      下 pin → GND（经 (300,270)→(120,270)→(120,250) 接 GND 网络符号）；
      C3 在 (150,140)，下 pin → -5V（直连 V- 引脚 (150,185)），
      上 pin → GND（经 (80,yt)→(80,250)→(120,250) 接 GND 网络符号）。
    须在 js_flags_noconnect（放网络符号）之后调用。
    """
    c2_xt, c2_yt, c2_xb, c2_yb = c2_pins
    c3_xt, c3_yt, c3_xb, c3_yb = c3_pins
    return f"""
const P = {{projectId:{_js(project_id)}, schematicName:'Schematic1', pageName:'P2'}};
async function wire(line, net){{
  try {{ const r = await eda.sch_SourcePrimitiveWire.add({{...P, line, net}}); return {{ok:true, id:r&&r.value&&r.value.primitiveId}}; }}
  catch(e){{ return {{ok:false, err:e.message}}; }}
}}
const out = {{}};
out.d1 = await wire([[{c2_xt},{c2_yt}],[{c2_xt},215],[265,215]], '+5V');
out.d2 = await wire([[{c2_xb},{c2_yb}],[{c2_xb},270],[120,270],[120,250]], 'GND');
out.d3 = await wire([[{c3_xb},{c3_yb}],[{c3_xb},185]], '-5V');
out.d4 = await wire([[{c3_xt},{c3_yt}],[80,{c3_yt}],[80,250],[120,250]], 'GND');
await eda.sch_SourceDocument.waitForPersistReady({{projectId:{_js(project_id)}}}).catch(e=>{{out.persistErr=e.message;}});
return out;
"""


def js_flags_noconnect(project_id, u1_primitive_id, unused_pin_ids, connect_gnd=True):
    """connect_gnd=False 时不放 GND 网络符号、也不连 +INA 到 GND
    （案例 2 埋坑：参比电极悬空）。"""
    pin_calls = "\n".join(
        f"await call('nc-{pid}', ()=>eda.sch_SourcePin.setNoConnect({{...P, primitiveId:{_js(u1_primitive_id)}, pinId:{_js(pid)}, noConnect:true}}));"
        for pid in unused_pin_ids)
    gnd_calls = "" if not connect_gnd else """
await call('flagGND', ()=>eda.sch_SourcePrimitiveComponent.addNetFlag({...P, type:'Ground', net:'GND', x:120, y:250, rotation:0}));
await call('wireGND', ()=>eda.sch_SourcePrimitiveWire.add({...P, line:[[150,195],[140,195],[140,250],[120,250]], net:'GND'}));"""
    return f"""
const P = {{projectId:{_js(project_id)}, schematicName:'Schematic1', pageName:'P2'}};
const out = {{}};
async function call(name, fn){{ try {{ out[name] = await fn(); }} catch(e){{ out[name] = 'ERR:'+e.message; }} }}
await call('flagVCC', ()=>eda.sch_SourcePrimitiveComponent.addNetFlag({{...P, type:'Power', net:'+5V', x:265, y:215, rotation:0}}));
await call('flagVEE', ()=>eda.sch_SourcePrimitiveComponent.addNetFlag({{...P, type:'Power', net:'-5V', x:145, y:185, rotation:0}}));{gnd_calls}
await call('wireVCC', ()=>eda.sch_SourcePrimitiveWire.add({{...P, line:[[250,215],[265,215]], net:'+5V'}}));
await call('wireVEE', ()=>eda.sch_SourcePrimitiveWire.add({{...P, line:[[150,185],[145,185]], net:'-5V'}}));
{pin_calls}
await eda.sch_SourceDocument.waitForPersistReady({{projectId:{_js(project_id)}}}).catch(e=>{{out.persistErr=e.message;}});
await eda.sch_Document.waitForAllDocsConsistent().catch(e=>{{out.consistentErr=e.message;}});
return out;
"""


def js_netlist_drc(page_uuid):
    return f"""
let tabId=null, tabErr=null;
try {{ tabId = await eda.dmt_EditorControl.openDocument({_js(page_uuid)}); }} catch(e){{ tabErr=e.message; }}
try {{ await eda.dmt_EditorControl.waitForDocumentReady(tabId); }} catch(e){{ tabErr=(tabErr||'')+' wait:'+e.message; }}
let consistent=null;
try {{ consistent = await eda.sch_Document.waitForAllDocsConsistent(); }} catch(e){{ consistent='ERR:'+e.message; }}
function parseNetlist(raw){{
  const o = (typeof raw === 'string') ? JSON.parse(raw) : raw;
  const out = {{}};
  for (const [uid, comp] of Object.entries(o.components||{{}})) {{
    const des = comp.props && comp.props.Designator;
    if (!des) continue;
    out[des] = {{}};
    for (const pin of Object.values(comp.pinInfoMap||{{}})) out[des][pin.name] = pin.net || '';
    out[des].__props = {{supplierId: comp.props['Supplier Part']||null,
      device: comp.props.Device||null, footprint: comp.props.Footprint||null}};
  }}
  return out;
}}
let netlist=null, nErr=null;
try {{ netlist = parseNetlist(await eda.sch_Netlist.getNetlist()); }} catch(e){{ nErr=e.message; }}
let violations=null, vErr=null;
try {{ violations = await eda.sch_Drc.check(true, false, true); }} catch(e){{ vErr=e.message; }}
let passed=null, pErr=null;
try {{ passed = await eda.sch_Drc.check(true, false, false); }} catch(e){{ pErr=e.message; }}
return {{tabId, tabErr, consistent: consistent?JSON.stringify(consistent).slice(0,500):null,
  netlist, nErr, violations, vErr, passed, pErr}};
"""


def js_import_pcb(pcb_uuid, project_id):
    return f"""
const out = {{}};
try {{ out.tabId = await eda.dmt_EditorControl.openDocument({_js(pcb_uuid)}); }} catch(e){{ out.tabErr=e.message; }}
try {{ out.ready = await eda.dmt_EditorControl.waitForDocumentReady(out.tabId); }} catch(e){{ out.readyErr=e.message; }}
try {{ out.active = await eda.dmt_EditorControl.activateDocument(out.tabId); }} catch(e){{ out.activeErr=e.message; }}
try {{ out.imported = await eda.pcb_Document.importChanges(undefined, true); }} catch(e){{ out.importErr=e.message; }}
await eda.sch_Document.waitForAllDocsConsistent().catch(e=>{{}});
await eda.sch_SourceDocument.waitForPersistReady({{projectId:{_js(project_id)}}}).catch(e=>{{out.persistErr=e.message;}});
try {{
  const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
  const comps = await eda.pcb_PrimitiveComponent.get(ids);
  out.pcbComps = comps.map(c=>({{des:c.designator, x:c.x, y:c.y, rot:c.rotation}}));
}} catch(e){{ out.pcbCompsErr=e.message; }}
try {{
  const o = JSON.parse(await eda.pcb_Net.getNetlist());
  out.pcbNetlist = {{}};
  for (const comp of Object.values(o.components||{{}})) {{
    const des = comp.props && comp.props.Designator;
    if (!des) continue;
    out.pcbNetlist[des] = {{}};
    for (const [num, pin] of Object.entries(comp.pinInfoMap||{{}})) out.pcbNetlist[des][num] = pin.net || '';
  }}
}} catch(e){{ out.pcbNetlistErr=e.message; }}
return out;
"""


def js_ratlines():
    return """
let rl=null;
try { rl = await eda.pcb_Document.getRatlines({limit:200}); } catch(e){ rl='ERR:'+e.message; }
return {total: rl&&rl.total, items: rl&&rl.items?rl.items.map(i=>({net:i.net})):null};
"""


def js_positions():
    return """
const ids = await eda.pcb_PrimitiveComponent.getAllPrimitiveId();
const comps = await eda.pcb_PrimitiveComponent.get(ids);
return comps.map(c=>({des:c.designator, x:c.x, y:c.y, rot:c.rotation, layer:c.layer}));
"""


def js_start_autolayout():
    return """
let job=null, e=null;
try { job = await eda.pcb_Document.startAutoLayout(); } catch(err){ e=err.message; }
return {job, e};
"""


def js_start_autoroute():
    return """
let job=null, e=null;
try { job = await eda.pcb_Document.startAutoRouting({
  optimization: EPCB_AutoRoutingOptimization.ULTRA_FAST,
  existingPrimitiveMode: EPCB_AutoRoutingExistingPrimitiveMode.REMOVE,
  engineConfig: { layers: [{id:1, dir:'V'},{id:2, dir:'H'}],
    classes: [{name:'SIG', nets:['IN','OUT'], width:10, priority:10},
              {name:'PWR', nets:['+5V','-5V','GND'], width:20, priority:5}] }
}); } catch(err){ e=err.message+' code='+(err.code||''); }
return {job, e};
"""


def js_poll_job(job_id):
    return f"""
let s=null, e=null;
try {{ s = await eda.pcb_Document.getAutoJobStatus({_js(job_id)}); }} catch(err){{ e=err.message; }}
return {{status: s?JSON.stringify(s).slice(0,2000):null, e}};
"""


def js_board_outline(x1, y1, x2, y2):
    return f"""
let out = {{}};
try {{
  const polygon = eda.pcb_MathPolygon.createPolygon([{x1}, {y1}, 'L', {x2}, {y1}, {x2}, {y2}, {x1}, {y2}, {x1}, {y1}]);
  const pl = await eda.pcb_PrimitivePolyline.create('', 11, polygon, 10, false);
  out.polylineId = pl.getState_PrimitiveId();
  out.polygon = pl.getState_Polygon().getSource().join(',');
}} catch(e){{ out.err = e.message; }}
return out;
"""


def js_delete_outline(polyline_id):
    return f"return await eda.pcb_PrimitivePolyline.delete({_js(polyline_id)}).catch(e=>'ERR:'+e.message);"


def js_pcb_drc():
    return """
let drc=null, dErr=null;
try { drc = await eda.pcb_Drc.check(true, false, true); } catch(e){ dErr=e.message; }
let passed=null, pErr=null;
try { passed = await eda.pcb_Drc.check(true, false, false); } catch(e){ pErr=e.message; }
let lines=null;
try { const ids = await eda.pcb_PrimitiveLine.getAllPrimitiveId(); lines = {count: ids.length}; } catch(e){ lines='ERR:'+e.message; }
return {drcCount: Array.isArray(drc)?drc.length:drc, drc: Array.isArray(drc)?drc.slice(0,20):null,
  dErr, passed, pErr, lines};
"""


def js_export(prefix):
    return f"""
async function toB64(file){{
  if(!file) return null;
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin=''; const CH=0x8000;
  for(let i=0;i<bytes.length;i+=CH){{ bin += String.fromCharCode.apply(null, bytes.subarray(i,i+CH)); }}
  return {{name: file.name, size: file.size, b64: btoa(bin)}};
}}
let gerber=null, gerberErr=null;
try {{ const g = await eda.pcb_ManufactureData.getGerberFile({_js(prefix+'_Gerber')}); gerber = await toB64(g); }} catch(e){{ gerberErr=e.message; }}
let bom=null, bomErr=null;
try {{ const f = await eda.pcb_ManufactureData.getBomFile({_js(prefix+'_BOM_PCB')},'xlsx'); bom = await toB64(f); }} catch(e){{ bomErr=e.message; }}
return {{gerber: gerber?{{name:gerber.name,size:gerber.size,b64:gerber.b64}}:null, gerberErr,
        bom: bom?{{name:bom.name,size:bom.size,b64:bom.b64}}:null, bomErr}};
"""


def js_export_sch_bom(page_uuid, prefix):
    return f"""
try {{ await eda.dmt_EditorControl.openDocument({_js(page_uuid)}); }} catch(e){{}}
async function toB64(file){{
  if(!file) return null;
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin=''; const CH=0x8000;
  for(let i=0;i<bytes.length;i+=CH){{ bin += String.fromCharCode.apply(null, bytes.subarray(i,i+CH)); }}
  return {{name: file.name, size: file.size, b64: btoa(bin)}};
}}
let bomSch=null, bomSchErr=null;
try {{ const f = await eda.sch_ManufactureData.getBomFile({_js(prefix+'_BOM_SCH')},'xlsx'); bomSch = await toB64(f); }} catch(e){{ bomSchErr=e.message; }}
return {{bomSch: bomSch?{{name:bomSch.name,size:bomSch.size,b64:bomSch.b64}}:null, bomSchErr}};
"""

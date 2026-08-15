import { spawn, spawnSync } from "child_process";
import cors from "cors";
import express from "express";
import fs from "fs";
import multer from "multer";
import os from "os";
import path from "path";
import rhino3dm from "rhino3dm";
import { fileURLToPath } from "url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const projectRoot = path.resolve(__dirname, "..");
const repoRoot = path.resolve(projectRoot, "..");
const scriptPath = path.join(projectRoot, "dxf_to_json.py");
const rhinoScriptPath = path.join(repoRoot, "rhino", "rhino_generate_model.py");
const uploadDir = path.join(projectRoot, "uploads");
const exportDir = path.join(projectRoot, "exports");
const defaultDxfPath = path.resolve(projectRoot, "..", "dt.dxf");

// 云端容器是全新文件系统，启动时确保工作目录存在
fs.mkdirSync(uploadDir, { recursive: true });
fs.mkdirSync(exportDir, { recursive: true });

const app = express();
const port = Number(process.env.PORT) || 5000;
const upload = multer({ dest: uploadDir });
let rhino3dmModulePromise = null;

app.use(cors());
app.use(express.json({ limit: "50mb" }));
app.use("/exports", express.static(exportDir));

function runPython(action, options = {}) {
  const { args = [], payload } = options;

  return new Promise((resolve, reject) => {
    const child = spawn("python", [scriptPath, action, ...args], {
      cwd: projectRoot,
      stdio: ["pipe", "pipe", "pipe"],
    });

    let stdout = "";
    let stderr = "";

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });

    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
    });

    child.on("error", (error) => {
      reject(new Error(error.message));
    });

    child.on("close", (code) => {
      if (code !== 0) {
        reject(new Error((stderr || stdout || "Python 脚本执行失败。").trim()));
        return;
      }

      try {
        resolve(JSON.parse(stdout));
      } catch (error) {
        reject(new Error(`Python 返回了无法解析的 JSON：${error.message}`));
      }
    });

    if (payload) {
      child.stdin.write(JSON.stringify(payload));
    }
    child.stdin.end();
  });
}

function validateSite(site) {
  if (!site || !Array.isArray(site.valid_cells) || !Array.isArray(site.boundary)) {
    throw new Error("site 数据不完整，请先完成场地解析。");
  }
}

function validateSelectedPlayground(selectedPlayground) {
  if (!selectedPlayground?.origin || !selectedPlayground?.w || !selectedPlayground?.h) {
    throw new Error("请先选择一个操场候选方案。");
  }
}

function validateStairsResult(stairsResult) {
  if (!stairsResult || !Array.isArray(stairsResult.all_stairs) || !stairsResult.corridors) {
    throw new Error("楼梯与走廊结果不完整，请先生成楼梯与走廊方案。");
  }
}

function validateClassroomResult(classroomResult) {
  if (!classroomResult || !Array.isArray(classroomResult.floors)) {
    throw new Error("教室结果不完整，请先生成多层教室。");
  }
}

function validateActivityResult(activityResult) {
  if (!activityResult || !Array.isArray(activityResult.floors)) {
    throw new Error("活动空间结果不完整，请先生成活动空间。");
  }
}

function parseEdgeWeights(body) {
  return {
    top: Number(body.edge_top ?? 1),
    right: Number(body.edge_right ?? 1),
    bottom: Number(body.edge_bottom ?? 1),
    left: Number(body.edge_left ?? 1),
  };
}

function asNumber(value, fallback = 0) {
  const next = Number(value);
  return Number.isFinite(next) ? next : fallback;
}

function rectangleCells(origin, width, height) {
  const cells = [];
  const i0 = Math.floor(asNumber(origin?.[0], NaN));
  const j0 = Math.floor(asNumber(origin?.[1], NaN));
  const w = Math.max(0, Math.floor(asNumber(width, 0)));
  const h = Math.max(0, Math.floor(asNumber(height, 0)));
  if (!Number.isFinite(i0) || !Number.isFinite(j0)) {
    return cells;
  }

  for (let i = i0; i < i0 + w; i += 1) {
    for (let j = j0; j < j0 + h; j += 1) {
      cells.push([i, j]);
    }
  }
  return cells;
}

function getRoomsForFloorPlan(floor, selectedPlanId = 1) {
  const plan = floor?.plan_options?.find((item) => item.id === Number(selectedPlanId)) || floor?.plan_options?.[0] || null;
  return plan?.rooms ?? floor?.rooms ?? floor?.classrooms ?? [];
}

function collectStairSpaces(stairsResult, floorHeights) {
  const totalHeight = floorHeights.reduce((sum, item) => sum + asNumber(item, 4000), 0);
  const unit = stairsResult?.stair_unit ?? { width: 1, height: 1 };
  const origins = Array.isArray(stairsResult?.all_stairs) ? stairsResult.all_stairs : [];

  if (origins.length) {
    return origins.map((origin, index) => ({
      type: "stair",
      name: `Stair ${index + 1}`,
      origin,
      width: unit.width ?? 1,
      height: unit.height ?? 1,
      floor_index: 0,
      extrude_height: totalHeight,
    }));
  }

  return [
    {
      type: "stair",
      name: "Stairs",
      cells: stairsResult?.all_stair_cells ?? [],
      floor_index: 0,
      extrude_height: totalHeight,
    },
  ];
}

const RHINO_LAYER_COLORS = {
  Site: { r: 35, g: 35, b: 35 },
  Classrooms: { r: 245, g: 114, b: 182 },
  Activity: { r: 14, g: 165, b: 233 },
  Corridors: { r: 37, g: 99, b: 235 },
  Walkways: { r: 236, g: 72, b: 153 },
  Stairs: { r: 239, g: 68, b: 68 },
  Playground: { r: 20, g: 184, b: 166 },
  Rooms: { r: 156, g: 163, b: 175 },
};

function getRhino3dmModule() {
  if (!rhino3dmModulePromise) {
    rhino3dmModulePromise = rhino3dm();
  }
  return rhino3dmModulePromise;
}

function getLayerNameForItem(item) {
  switch (String(item?.type ?? "").toLowerCase()) {
    case "playground":
      return "Playground";
    case "corridor":
      return "Corridors";
    case "walkway":
      return "Walkways";
    case "stair":
      return "Stairs";
    case "classroom":
      return "Classrooms";
    case "activity":
      return "Activity";
    default:
      return "Rooms";
  }
}

function getFloorZ(floorHeights, floorIndex) {
  let z = 0;
  for (let index = 0; index < Math.max(0, floorIndex); index += 1) {
    z += asNumber(floorHeights[index], 4000);
  }
  return z;
}

function getItemBox(layout, item, origin, width, height) {
  const cellSize = asNumber(layout.cell_size, 4000);
  const floorIndex = Math.floor(asNumber(item.floor_index, 0));
  const floorHeights = layout.floor_heights ?? [4000, 4000, 4000, 4000];
  const z0 = getFloorZ(floorHeights, floorIndex);
  const boxHeight = asNumber(item.extrude_height, asNumber(floorHeights[floorIndex], 4000));
  const x0 = asNumber(origin?.[0], 0) * cellSize;
  const y0 = asNumber(origin?.[1], 0) * cellSize;
  return {
    x0,
    y0,
    z0,
    x1: x0 + asNumber(width, 1) * cellSize,
    y1: y0 + asNumber(height, 1) * cellSize,
    z1: z0 + boxHeight,
  };
}

function collectLayoutBoxes(layout) {
  const boxes = [];
  for (const item of [...(layout.spaces ?? []), ...(layout.corridors ?? [])]) {
    if (item.origin) {
      boxes.push({
        item,
        box: getItemBox(layout, item, item.origin, item.width ?? item.w ?? 1, item.height ?? item.h ?? 1),
      });
      continue;
    }

    let cellIndex = 0;
    for (const cell of item.cells ?? []) {
      cellIndex += 1;
      boxes.push({
        item,
        box: getItemBox(layout, item, cell, 1, 1),
        boxIndex: cellIndex,
      });
    }
  }
  return boxes;
}

function getOriginShift(boxes) {
  if (!boxes.length) {
    return { x: 0, y: 0, z: 0 };
  }

  return {
    x: Math.min(...boxes.map(({ box }) => box.x0)),
    y: Math.min(...boxes.map(({ box }) => box.y0)),
    z: Math.min(...boxes.map(({ box }) => box.z0)),
  };
}

function getSiteGridEdges(layout) {
  const cellSize = asNumber(layout.cell_size, 4000);
  const edgeMap = new Map();

  const addEdge = (a, b) => {
    const keyA = `${a[0]},${a[1]}`;
    const keyB = `${b[0]},${b[1]}`;
    const key = keyA < keyB ? `${keyA}|${keyB}` : `${keyB}|${keyA}`;
    edgeMap.set(key, [a, b]);
  };

  for (const cell of layout.valid_cells ?? []) {
    const i = asNumber(cell?.[0], NaN);
    const j = asNumber(cell?.[1], NaN);
    if (!Number.isFinite(i) || !Number.isFinite(j)) {
      continue;
    }

    const x0 = i * cellSize;
    const y0 = j * cellSize;
    const x1 = x0 + cellSize;
    const y1 = y0 + cellSize;
    addEdge([x0, y0, 0], [x1, y0, 0]);
    addEdge([x1, y0, 0], [x1, y1, 0]);
    addEdge([x1, y1, 0], [x0, y1, 0]);
    addEdge([x0, y1, 0], [x0, y0, 0]);
  }

  return Array.from(edgeMap.values());
}

function addSiteGridLines(rhino, doc, layerIndexes, layout, originShift) {
  const attributes = new rhino.ObjectAttributes();
  attributes.layerIndex = layerIndexes.get("Site") ?? 0;
  attributes.name = "Site grid";

  let count = 0;
  for (const [from, to] of getSiteGridEdges(layout)) {
    doc.objects().addLine(
      [from[0] - originShift.x, from[1] - originShift.y, from[2] - originShift.z],
      [to[0] - originShift.x, to[1] - originShift.y, to[2] - originShift.z],
      attributes,
    );
    count += 1;
  }
  return count;
}

function addBoxMesh(rhino, doc, layerIndexes, item, box, originShift, boxIndex = 0) {
  const x0 = box.x0 - originShift.x;
  const y0 = box.y0 - originShift.y;
  const z0 = box.z0 - originShift.z;
  const x1 = box.x1 - originShift.x;
  const y1 = box.y1 - originShift.y;
  const z1 = box.z1 - originShift.z;

  const mesh = new rhino.Mesh();
  const vertices = mesh.vertices();
  vertices.add(x0, y0, z0);
  vertices.add(x1, y0, z0);
  vertices.add(x1, y1, z0);
  vertices.add(x0, y1, z0);
  vertices.add(x0, y0, z1);
  vertices.add(x1, y0, z1);
  vertices.add(x1, y1, z1);
  vertices.add(x0, y1, z1);

  const faces = mesh.faces();
  faces.addQuadFace(0, 1, 2, 3);
  faces.addQuadFace(4, 7, 6, 5);
  faces.addQuadFace(0, 4, 5, 1);
  faces.addQuadFace(1, 5, 6, 2);
  faces.addQuadFace(2, 6, 7, 3);
  faces.addQuadFace(3, 7, 4, 0);
  mesh.normals().computeNormals();

  const attributes = new rhino.ObjectAttributes();
  const layerName = getLayerNameForItem(item);
  attributes.layerIndex = layerIndexes.get(layerName) ?? 0;
  attributes.name = boxIndex ? `${item.name || item.type || layerName} ${boxIndex}` : item.name || item.type || layerName;
  doc.objects().addMesh(mesh, attributes);
}

async function runRhino3dmExport(layout) {
  const rhino = await getRhino3dmModule();
  const doc = new rhino.File3dm();
  const layerIndexes = new Map();

  for (const [name, color] of Object.entries(RHINO_LAYER_COLORS)) {
    const layer = new rhino.Layer();
    layer.name = name;
    layer.color = color;
    layerIndexes.set(name, doc.layers().add(layer));
  }

  const jobId = `rhino3dm-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  const jobDir = path.join(exportDir, "rhino", jobId);
  const outputPath = path.join(jobDir, `selected-scheme-${layout.scheme_seed ?? "current"}.3dm`);
  fs.mkdirSync(jobDir, { recursive: true });

  const boxes = collectLayoutBoxes(layout);
  const originShift = getOriginShift(boxes);
  const gridLineCount = addSiteGridLines(rhino, doc, layerIndexes, layout, originShift);
  let spaceCount = 0;
  let corridorCount = 0;
  for (const { item, box, boxIndex } of boxes) {
    addBoxMesh(rhino, doc, layerIndexes, item, box, originShift, boxIndex);
    if ((layout.corridors ?? []).includes(item)) {
      corridorCount += 1;
    } else {
      spaceCount += 1;
    }
  }

  const bytes = doc.toByteArray();
  fs.writeFileSync(outputPath, Buffer.from(bytes));
  fs.writeFileSync(
    path.join(jobDir, "done.txt"),
    `rhino3dm direct export\nobjects=${spaceCount + corridorCount + gridLineCount}\nspaces=${spaceCount}\ncorridors=${corridorCount}\nsite_grid_lines=${gridLineCount}\norigin_shift=${JSON.stringify(originShift)}\n`,
    "utf8",
  );

  return {
    jobId,
    outputPath,
    downloadUrl: `/exports/rhino/${jobId}/${path.basename(outputPath)}`,
    log: `rhino3dm direct export objects=${spaceCount + corridorCount + gridLineCount}`,
  };
}

function buildRhinoLayout(body) {
  const {
    site,
    cell_size: cellSize,
    selected_playground: selectedPlayground,
    stairs_result: stairsResult,
    classroom_result: classroomResult,
    activity_result: activityResult,
    walkway_result: walkwayResult,
    selected_classroom_plan_id: selectedClassroomPlanId = 1,
    scheme_seed: schemeSeed = null,
  } = body;

  validateSite(site);
  validateSelectedPlayground(selectedPlayground);
  validateStairsResult(stairsResult);
  validateClassroomResult(classroomResult);

  const floorIndexes = [
    0,
    ...(classroomResult?.floors ?? []).map((floor) => asNumber(floor.floor_index, 0)),
    ...(activityResult?.floors ?? []).map((floor) => asNumber(floor.floor_index, 0)),
    ...(walkwayResult?.floors ?? []).map((floor) => asNumber(floor.floor_index, 0)),
  ];
  const floorCount = Math.max(4, Math.max(...floorIndexes) + 1);
  const floorHeights = Array.from({ length: floorCount }, (_, index) => asNumber(body.floor_heights?.[index], 4000));
  const spaces = [];
  const corridors = [];

  for (const floorIndex of [0, 1, 2]) {
    spaces.push({
      type: "playground",
      name: `Playground F${floorIndex + 1}`,
      origin: selectedPlayground.origin,
      width: selectedPlayground.w,
      height: selectedPlayground.h,
      floor_index: floorIndex,
      extrude_height: asNumber(floorHeights[floorIndex], 4000),
    });
  }

  spaces.push(...collectStairSpaces(stairsResult, floorHeights));

  for (const floor of classroomResult?.floors ?? []) {
    const floorIndex = asNumber(floor.floor_index, 0);
    for (const [index, room] of getRoomsForFloorPlan(floor, selectedClassroomPlanId).entries()) {
      const width = room.width ?? room.w;
      const height = room.height ?? room.h;
      const item = {
        type: "classroom",
        name: room.name || `Classroom F${floorIndex + 1}-${index + 1}`,
        floor_index: floorIndex,
      };

      if (room.origin && width && height) {
        spaces.push({
          ...item,
          origin: room.origin,
          width,
          height,
        });
      } else if (room.cells?.length) {
        spaces.push({
          ...item,
          cells: room.cells,
        });
      }
    }
  }

  for (const floor of activityResult?.floors ?? []) {
    const floorIndex = asNumber(floor.floor_index, 0);
    const units = floor.units?.length ? floor.units : [{ cells: floor.cells ?? [], id: 1 }];
    for (const unit of units) {
      if (unit.cells?.length) {
        spaces.push({
          type: "activity",
          name: `${floor.label || `F${floorIndex + 1} Activity`} ${unit.id ?? ""}`.trim(),
          cells: unit.cells,
          floor_index: floorIndex,
          extrude_height: 500,
        });
      }
    }
  }

  for (const floor of walkwayResult?.floors ?? []) {
    if (!floor.cells?.length) {
      continue;
    }
    const floorIndex = asNumber(floor.floor_index, 0);
    corridors.push({
      type: "walkway",
      name: floor.label || `F${floorIndex + 1} Walkway`,
      cells: floor.cells,
      floor_index: floorIndex,
      extrude_height: 500,
    });
  }

  return {
    version: "1.0.0",
    source: "result_overview_selected_scheme",
    scheme_seed: schemeSeed,
    cell_size: asNumber(cellSize, asNumber(site.cell_size, 4000)),
    floor_heights: floorHeights,
    boundary: site.boundary ?? [],
    valid_cells: site.valid_cells ?? [],
    spaces,
    corridors,
    debug: {
      selected_classroom_plan_id: selectedClassroomPlanId,
      valid_cell_count: site.valid_cells?.length ?? 0,
      playground_cell_count: rectangleCells(selectedPlayground.origin, selectedPlayground.w, selectedPlayground.h).length,
    },
  };
}

function resolveRhinoExecutable() {
  const readRegistryAppPath = (key) => {
    const result = spawnSync("reg", ["query", key, "/ve"], { encoding: "utf8" });
    if (result.status !== 0 || !result.stdout) {
      return null;
    }

    const match = result.stdout.match(/REG_\w+\s+(.+Rhino\.exe)/i);
    return match?.[1]?.trim() ?? null;
  };

  const registryCandidates = [
    readRegistryAppPath("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\Rhino.exe"),
    readRegistryAppPath("HKCU\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\Rhino.exe"),
  ];
  const candidates = [
    process.env.RHINO_EXE,
    "E:\\Rhino\\System\\Rhino.exe",
    "D:\\Rhino\\System\\Rhino.exe",
    "C:\\Program Files\\Rhino 8\\System\\Rhino.exe",
    "C:\\Program Files\\Rhino 7\\System\\Rhino.exe",
    "C:\\Program Files\\Rhino 6\\System\\Rhino.exe",
    ...registryCandidates,
  ].filter(Boolean);

  const found = candidates.find((candidate) => fs.existsSync(candidate));
  if (!found) {
    throw new Error("未找到 Rhino.exe。请安装 Rhino，或设置环境变量 RHINO_EXE 指向 Rhino.exe。");
  }
  return found;
}

function runRhinoExport(layout) {
  return new Promise((resolve, reject) => {
    const rhinoExe = resolveRhinoExecutable();
    const jobId = `rhino-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const jobDir = path.join(exportDir, "rhino", jobId);
    const runDir = fs.mkdtempSync(path.join(os.tmpdir(), "rhino-export-"));
    fs.mkdirSync(jobDir, { recursive: true });

    const scriptForRhino = path.join(runDir, "rhino_generate_model.py");
    const layoutPath = path.join(runDir, "layout.json");
    const tempOutputPath = path.join(runDir, `selected-scheme-${layout.scheme_seed ?? "current"}.3dm`);
    const outputPath = path.join(jobDir, path.basename(tempOutputPath));
    const donePath = path.join(runDir, "done.txt");
    const errorPath = path.join(runDir, "error.txt");
    fs.copyFileSync(rhinoScriptPath, scriptForRhino);
    fs.writeFileSync(layoutPath, JSON.stringify(layout, null, 2), "utf8");

    const runScriptMacro = `-_RunPythonScript (${scriptForRhino})`;
    const child = spawn(rhinoExe, ["/nosplash", `/runscript=${runScriptMacro}`], {
      cwd: runDir,
      env: {
        ...process.env,
        RHINO_LAYOUT_JSON: layoutPath,
        RHINO_OUTPUT_3DM: tempOutputPath,
        RHINO_DONE_FILE: donePath,
        RHINO_ERROR_FILE: errorPath,
      },
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";
    let stderr = "";
    const timeout = setTimeout(() => {
      child.kill();
      reject(new Error("Rhino 导出超时。Rhino 已启动但没有完成脚本，请关闭弹出的 Rhino 窗口后重试。"));
    }, 90 * 1000);

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", (error) => {
      clearTimeout(timeout);
      reject(error);
    });
    child.on("close", (code) => {
      clearTimeout(timeout);
      const rhinoError = fs.existsSync(errorPath) ? fs.readFileSync(errorPath, "utf8") : "";
      if (code !== 0 || !fs.existsSync(tempOutputPath)) {
        reject(new Error((rhinoError || stderr || stdout || "Rhino 3DM 导出失败。").trim()));
        return;
      }
      fs.copyFileSync(tempOutputPath, outputPath);
      if (fs.existsSync(donePath)) {
        fs.copyFileSync(donePath, path.join(jobDir, "done.txt"));
      }
      if (fs.existsSync(errorPath)) {
        fs.copyFileSync(errorPath, path.join(jobDir, "error.txt"));
      }
      resolve({
        jobId,
        outputPath,
        downloadUrl: `/exports/rhino/${jobId}/${path.basename(outputPath)}`,
        log: fs.existsSync(donePath) ? fs.readFileSync(donePath, "utf8") : stdout,
      });
    });
  });
}

app.get("/api/health", (req, res) => {
  res.json({
    ok: true,
    message: "后端服务运行正常",
  });
});

app.post("/api/dxf", upload.single("dxf"), async (req, res) => {
  const cell = Number(req.body.cell) || 3000;
  const edgeWeights = parseEdgeWeights(req.body);
  const dxfPath = req.file ? path.resolve(req.file.path) : defaultDxfPath;

  try {
    if (!fs.existsSync(dxfPath)) {
      return res.status(400).json({
        message: "DXF 解析失败",
        details: `未找到默认 DXF 文件：${dxfPath}`,
      });
    }

    const site = await runPython("parse_site", {
      args: [dxfPath, String(cell), JSON.stringify(edgeWeights)],
    });

    return res.json(site);
  } catch (error) {
    return res.status(400).json({
      message: "DXF 解析失败",
      details: error.message,
    });
  }
});

app.post("/api/playgrounds", async (req, res) => {
  try {
    const { site, playground } = req.body;
    validateSite(site);

    const result = await runPython("enumerate_playgrounds", {
      payload: { site, playground },
    });

    return res.json(result);
  } catch (error) {
    return res.status(400).json({
      message: "操场候选生成失败",
      details: error.message,
    });
  }
});

app.post("/api/stairs", async (req, res) => {
  try {
    const {
      site,
      selected_playground: selectedPlayground,
      ground_floor_result: groundFloorResult,
      stairs,
    } = req.body;
    validateSite(site);
    validateSelectedPlayground(selectedPlayground);

    const result = await runPython("solve_stairs", {
      payload: {
        site,
        selected_playground: selectedPlayground,
        ground_floor_result: groundFloorResult ?? null,
        stairs,
      },
    });

    return res.json(result);
  } catch (error) {
    return res.status(400).json({
      message: "楼梯与走廊方案生成失败",
      details: error.message,
    });
  }
});

app.post("/api/classrooms", async (req, res) => {
  try {
    const { site, stairs_result: stairsResult, floor_generation: floorGeneration } = req.body;
    validateSite(site);
    validateStairsResult(stairsResult);

    const result = await runPython("generate_classrooms", {
      payload: {
        site,
        stairs_result: stairsResult,
        floor_generation: floorGeneration ?? {},
      },
    });

    return res.json(result);
  } catch (error) {
    return res.status(400).json({
      message: "教室生成失败",
      details: error.message,
    });
  }
});

app.post("/api/ground-floor", async (req, res) => {
  try {
    const {
      site,
      selected_playground: selectedPlayground,
      stairs_result: stairsResult,
      ground_floor: groundFloor,
    } = req.body;
    validateSite(site);

    const result = await runPython("generate_ground_floor", {
      payload: {
        site,
        selected_playground: selectedPlayground ?? null,
        stairs_result: stairsResult ?? null,
        ground_floor: groundFloor ?? {},
      },
    });

    return res.json(result);
  } catch (error) {
    return res.status(400).json({
      message: "首层功能空间生成失败",
      details: error.message,
    });
  }
});

app.post("/api/walkways", async (req, res) => {
  try {
    const {
      site,
      stairs_result: stairsResult,
      classroom_result: classroomResult,
      activity_result: activityResult,
    } = req.body;
    validateSite(site);
    validateStairsResult(stairsResult);
    validateClassroomResult(classroomResult);
    validateActivityResult(activityResult);

    const result = await runPython("generate_walkways", {
      payload: {
        site,
        stairs_result: stairsResult,
        classroom_result: classroomResult,
        activity_result: activityResult,
      },
    });

    return res.json(result);
  } catch (error) {
    return res.status(400).json({
      message: "走道生成失败",
      details: error.message,
    });
  }
});

app.post("/api/export-rhino", async (req, res) => {
  try {
    const layout = buildRhinoLayout(req.body);
    const result = await runRhino3dmExport(layout);

    return res.json({
      ok: true,
      download_url: result.downloadUrl,
      job_id: result.jobId,
      log: result.log,
      counts: {
        spaces: layout.spaces.length,
        corridors: layout.corridors.length,
      },
    });
  } catch (error) {
    return res.status(400).json({
      message: "Rhino 3DM 导出失败",
      details: error.message,
    });
  }
});
app.listen(port, () => {
  console.log(`Server running on http://localhost:${port}`);
});

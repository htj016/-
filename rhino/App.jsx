import { useEffect, useMemo, useRef, useState } from "react";
import {
  AimOutlined,
  ApartmentOutlined,
  CheckCircleOutlined,
  DownloadOutlined,
  HeatMapOutlined,
  InboxOutlined,
  RadarChartOutlined,
  RiseOutlined,
  ShareAltOutlined,
  TableOutlined,
  TrophyOutlined,
} from "@ant-design/icons";
import {
  Button,
  Card,
  Col,
  Empty,
  Input,
  InputNumber,
  List,
  Row,
  Segmented,
  Select,
  Slider,
  Space,
  Statistic,
  Steps,
  Switch,
  Tag,
  Typography,
  Upload,
  message,
} from "antd";

const { Dragger } = Upload;
const { Title, Paragraph, Text } = Typography;

const API_BASE = "";
const CANVAS_SIZE = 900;
const CANDIDATE_DISPLAY_LIMIT = 12;
const ORTHOGONAL_DELTAS = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
];

const defaultEdgeWeights = {
  top: 50,
  right: 50,
  bottom: 50,
  left: 50,
};

const defaultPlaygroundParams = {
  width: 30,
  height: 15,
  allow_rotate: false,
  must_attach_edge: true,
};

const defaultPlaygroundEdgeWeights = {
  top: 50,
  right: 50,
  bottom: 50,
  left: 50,
};

const defaultStairsParams = {
  option_count: 5,
  min_dist_cells: 6,
  max_neighbor_dist: 12,
  min_edge_buffer: 3,
  step: 1,
};

const defaultClassroomParams = {
  floor_count: 4,
  count_per_floor: 6,
  iterations: 2,
  room_size: 2,
  room_width: 2,
  room_height: 2,
  room_width_b: 3,
  room_height_b: 2,
  corridor_contact_min: 1,
  single_loaded_corridor: false,
  start_floor: 1,
  reserved: {},
};

const defaultGroundFloorUnits = [
  { key: "canteen", name: "CAF", width: 15, height: 8 },
  { key: "auditorium", name: "AUD", width: 10, height: 7 },
  { key: "library", name: "LIB", width: 15, height: 8 },
  { key: "laboratory", name: "LAB", width: 21, height: 2 },
  { key: "clinic", name: "MED", width: 3, height: 2 },
  { key: "art_room", name: "ART", width: 3, height: 2 },
  { key: "health_room", name: "HLT", width: 4, height: 2 },
  { key: "computer_room", name: "CPU", width: 3, height: 2 },
];

const defaultGroundFloorParams = {
  attempts: 450,
  seed: "",
  units: Object.fromEntries(defaultGroundFloorUnits.map((unit) => [unit.key, { width: unit.width, height: unit.height }])),
};

const defaultFloorHeightsText = "4500, 3600, 3600, 3600";

const groundFloorPalette = [
  "rgba(20, 184, 166, 0.54)",
  "rgba(234, 179, 8, 0.52)",
  "rgba(59, 130, 246, 0.50)",
  "rgba(239, 68, 68, 0.48)",
  "rgba(16, 185, 129, 0.50)",
  "rgba(217, 70, 239, 0.46)",
  "rgba(245, 158, 11, 0.48)",
  "rgba(99, 102, 241, 0.48)",
];

const groundFloorStroke = ["#0f766e", "#a16207", "#1d4ed8", "#b91c1c", "#047857", "#a21caf", "#b45309", "#4338ca"];
function toNumber(value, fallback) {
  const next = Number(value);
  return Number.isFinite(next) ? next : fallback;
}

function buildProjection(bounds) {
  const width = Math.max(1, (bounds?.maxx ?? 1) - (bounds?.minx ?? 0));
  const height = Math.max(1, (bounds?.maxy ?? 1) - (bounds?.miny ?? 0));
  const padding = 56;
  const scale = Math.min((CANVAS_SIZE - padding * 2) / width, (CANVAS_SIZE - padding * 2) / height);
  const offsetX = (CANVAS_SIZE - width * scale) / 2 - (bounds?.minx ?? 0) * scale;
  const offsetY = (CANVAS_SIZE - height * scale) / 2 - (bounds?.miny ?? 0) * scale;

  return {
    point([x, y]) {
      return {
        x: offsetX + x * scale,
        y: CANVAS_SIZE - (offsetY + y * scale),
      };
    },
    rect(x, y, w, h) {
      return {
        x: offsetX + x * scale,
        y: CANVAS_SIZE - (offsetY + (y + h) * scale),
        w: w * scale,
        h: h * scale,
      };
    },
  };
}

function getWeightColor(weight, minWeight, maxWeight) {
  if (!Number.isFinite(weight)) {
    return "rgba(148, 163, 184, 0.18)";
  }

  const span = Math.max(1, maxWeight - minWeight);
  const ratio = Math.max(0, Math.min(1, (weight - minWeight) / span));
  const hue = 210 - ratio * 160;
  const lightness = 92 - ratio * 34;
  return `hsl(${hue} 78% ${lightness}%)`;
}

function formatLength(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) {
    return "--";
  }
  return Number.isInteger(numeric) ? `${numeric}` : numeric.toFixed(1);
}

function cellKey(cell) {
  return `${cell[0]},${cell[1]}`;
}

function getRoomsForFloorPlan(floor, planId) {
  const plan = floor?.plan_options?.find((item) => item.id === Number(planId)) || floor?.plan_options?.[0] || null;
  return plan?.rooms ?? floor?.classrooms ?? [];
}

function parseFloorHeights(value, floorCount) {
  const parsed = String(value || "")
    .replace(/[\[\]]/g, "")
    .split(/[,，\s]+/)
    .map((item) => Number(item))
    .filter((item) => Number.isFinite(item) && item > 0);

  const heights = parsed.length ? parsed : [4500, 3600, 3600, 3600];
  while (heights.length < floorCount) {
    heights.push(3600);
  }
  return heights.slice(0, floorCount);
}

function drawLabel(ctx, x, y, text, fillStyle) {
  ctx.save();
  ctx.font = "bold 12px sans-serif";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillStyle = "rgba(255,255,255,0.92)";
  ctx.fillRect(x + 8, y - 10, ctx.measureText(text).width + 10, 20);
  ctx.fillStyle = fillStyle;
  ctx.fillText(text, x + 13, y);
  ctx.restore();
}

async function requestJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error(`无法连接到后端服务：${error.message}`);
  }
  const payload = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(payload.details || payload.message || "请求失败");
  }

  return payload;
}

function App() {
  const canvasRef = useRef(null);
  const [file, setFile] = useState(null);
  const [fileList, setFileList] = useState([]);
  const [cell, setCell] = useState(3000);
  const [edgeWeights, setEdgeWeights] = useState(defaultEdgeWeights);

  const [siteResult, setSiteResult] = useState(null);
  const [playgroundParams, setPlaygroundParams] = useState(defaultPlaygroundParams);
  const [playgroundEdgeWeights, setPlaygroundEdgeWeights] = useState(defaultPlaygroundEdgeWeights);
  const [playgroundCandidates, setPlaygroundCandidates] = useState([]);
  const [playgroundCount, setPlaygroundCount] = useState(0);
  const [recommendedPlaygroundId, setRecommendedPlaygroundId] = useState(null);
  const [selectedPlaygroundId, setSelectedPlaygroundId] = useState(null);

  const [stairsParams, setStairsParams] = useState(defaultStairsParams);
  const [stairsOptions, setStairsOptions] = useState([]);
  const [selectedStairsOptionId, setSelectedStairsOptionId] = useState(null);
  const [selectedCorridorOptionId, setSelectedCorridorOptionId] = useState(null);
  const [stairsResult, setStairsResult] = useState(null);
  const [originalStairsResult, setOriginalStairsResult] = useState(null);

  const [classroomParams, setClassroomParams] = useState(defaultClassroomParams);
  const [classroomResult, setClassroomResult] = useState(null);
  const [groundFloorParams, setGroundFloorParams] = useState(defaultGroundFloorParams);
  const [groundFloorResult, setGroundFloorResult] = useState(null);
  const [floorHeightsText, setFloorHeightsText] = useState(defaultFloorHeightsText);
  const [playgroundExtrudeHeight, setPlaygroundExtrudeHeight] = useState(300);
  const [visibleLayerKeys, setVisibleLayerKeys] = useState(["ground"]);
  const [activeFloorIndex, setActiveFloorIndex] = useState(1);
  const [canvasZoom, setCanvasZoom] = useState(1);
  const [selectedClassroomPlanId, setSelectedClassroomPlanId] = useState(1);

  const [parsing, setParsing] = useState(false);
  const [generatingPlaygrounds, setGeneratingPlaygrounds] = useState(false);
  const [generatingStairs, setGeneratingStairs] = useState(false);
  const [generatingClassrooms, setGeneratingClassrooms] = useState(false);
  const [generatingGroundFloor, setGeneratingGroundFloor] = useState(false);
  const [exportingRhino, setExportingRhino] = useState(false);

  const selectedPlayground = useMemo(
    () => playgroundCandidates.find((item) => item.id === selectedPlaygroundId) || null,
    [playgroundCandidates, selectedPlaygroundId],
  );

  const visibleCandidates = useMemo(
    () => playgroundCandidates.slice(0, CANDIDATE_DISPLAY_LIMIT),
    [playgroundCandidates],
  );

  const activeFloor = useMemo(
    () => classroomResult?.floors?.find((item) => item.floor_index === Number(activeFloorIndex)) || null,
    [activeFloorIndex, classroomResult],
  );

  const activeClassroomPlan = useMemo(
    () => activeFloor?.plan_options?.find((item) => item.id === Number(selectedClassroomPlanId)) || activeFloor?.plan_options?.[0] || null,
    [activeFloor, selectedClassroomPlanId],
  );

  const layerOptions = useMemo(() => {
    const options = [];
    if (groundFloorResult?.spaces?.length) {
      options.push({ label: "1F 功能空间", value: "ground" });
    }
    for (const floor of classroomResult?.floors ?? []) {
      if (floor.generated) {
        options.push({ label: floor.label, value: `classroom-${floor.floor_index}` });
      }
    }
    return options;
  }, [classroomResult, groundFloorResult]);

  const summaryItems = [
    {
      title: "场地解析",
      status: siteResult ? "finish" : "process",
      description: siteResult ? `已解析 ${siteResult.valid_cells?.length ?? 0} 个有效网格` : "上传 DXF 并生成边界与有效网格",
    },
    {
      title: "操场候选",
      status: playgroundCount > 0 ? "finish" : siteResult ? "process" : "wait",
      description: playgroundCount > 0 ? `已生成 ${playgroundCount} 个候选，含推荐方案` : "生成操场候选并计算噪音权重推荐",
    },
    {
      title: "楼梯与走廊",
      status: stairsResult ? "finish" : selectedPlayground ? "process" : "wait",
      description: stairsResult
        ? `楼梯 ${stairsResult.all_stairs?.length ?? 0} 个，走廊 ${stairsResult.corridors?.count ?? 0} 格`
        : "选定操场后生成楼梯与走廊",
    },
    {
      title: "多层教室",
      status: classroomResult ? "finish" : stairsResult ? "process" : "wait",
      description: classroomResult
        ? `已生成 ${classroomResult.floors?.reduce((sum, item) => sum + (item.count || 0), 0) ?? 0} 个教室`
        : "基于走廊与跨层约束生成 2F 以上教室",
    },
  ];

  const drawLayoutCanvas = (canvas, options = {}) => {
    if (!canvas) {
      return;
    }

    const { classroomPlan = null, selectedPlanId = selectedClassroomPlanId, showConfiguredLayers = true } = options;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);

    if (!siteResult) {
      return;
    }

    const projection = buildProjection(siteResult.bounds);
    const displayedWeights = classroomResult?.effective_cell_weights ?? siteResult.cell_weights;
    const weightItems = displayedWeights?.cells ?? [];
    const weightMin = displayedWeights?.min ?? 0;
    const weightMax = displayedWeights?.max ?? 0;

    for (const item of weightItems) {
      const [i, j] = item.cell;
      const rect = projection.rect(i * cell, j * cell, cell, cell);
      ctx.fillStyle = getWeightColor(item.weight, weightMin, weightMax);
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
    }

    for (const rectInfo of siteResult.cell_rects ?? []) {
      const rect = projection.rect(rectInfo.x, rectInfo.y, rectInfo.w, rectInfo.h);
      ctx.strokeStyle = "rgba(15, 23, 42, 0.08)";
      ctx.lineWidth = 1;
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
    }

    for (const corridorCell of stairsResult?.corridors?.cells ?? []) {
      const rect = projection.rect(corridorCell[0] * cell, corridorCell[1] * cell, cell, cell);
      ctx.save();
      ctx.fillStyle = "rgba(37, 99, 235, 0.72)";
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
    }

    for (const candidate of visibleCandidates) {
      const [i0, j0] = candidate.origin;
      const rect = projection.rect(i0 * cell, j0 * cell, candidate.w * cell, candidate.h * cell);
      const isRecommended = candidate.id === recommendedPlaygroundId;
      const isSelected = candidate.id === selectedPlaygroundId;
      ctx.save();
      ctx.strokeStyle = isSelected
        ? "rgba(15, 118, 110, 0.98)"
        : isRecommended
          ? "rgba(234, 179, 8, 0.9)"
          : "rgba(37, 99, 235, 0.32)";
      ctx.fillStyle = isSelected
        ? "rgba(15, 118, 110, 0.14)"
        : isRecommended
          ? "rgba(250, 204, 21, 0.12)"
          : "rgba(59, 130, 246, 0.05)";
      ctx.lineWidth = isSelected ? 3.5 : isRecommended ? 2.5 : 1.5;
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
    }

    if (selectedPlayground) {
      const [i0, j0] = selectedPlayground.origin;
      const rect = projection.rect(i0 * cell, j0 * cell, selectedPlayground.w * cell, selectedPlayground.h * cell);
      ctx.save();
      ctx.strokeStyle = "rgba(13, 148, 136, 1)";
      ctx.lineWidth = 4;
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
    }

    const drawGroundFloorSpace = (space, index) => {
      const rect = projection.rect(space.origin[0] * cell, space.origin[1] * cell, space.width * cell, space.height * cell);
      ctx.save();
      ctx.fillStyle = groundFloorPalette[index % groundFloorPalette.length];
      ctx.strokeStyle = groundFloorStroke[index % groundFloorStroke.length];
      ctx.lineWidth = 2;
      ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
      ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
      ctx.restore();
      drawLabel(ctx, rect.x + 8, rect.y + 16, space.name, groundFloorStroke[index % groundFloorStroke.length]);
    };

    if (visibleLayerKeys.includes("ground")) {
      groundFloorResult?.spaces?.forEach(drawGroundFloorSpace);
    }

    const classroomPalette = [
      "rgba(244, 114, 182, 0.48)",
      "rgba(168, 85, 247, 0.48)",
      "rgba(34, 197, 94, 0.48)",
      "rgba(249, 115, 22, 0.48)",
    ];
    const classroomStroke = ["#be185d", "#7e22ce", "#15803d", "#c2410c"];

    const getClassroomRooms = (floor) => {
      if (!floor) {
        return [];
      }
      return getRoomsForFloorPlan(floor, selectedPlanId);
    };

    const drawClassroomFloor = (floor) => {
      const rooms = floor.rooms ?? (floor.plan_options ? getClassroomRooms(floor) : floor.classrooms ?? []);
      rooms.forEach((room) => {
        room.cells.forEach(([i, j]) => {
          const rect = projection.rect(i * cell, j * cell, cell, cell);
          ctx.save();
          ctx.fillStyle = classroomPalette[floor.floor_index % classroomPalette.length];
          ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
          ctx.strokeStyle = classroomStroke[floor.floor_index % classroomStroke.length];
          ctx.lineWidth = 1.2;
          ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
          ctx.restore();
        });
      });
    };

    if (classroomPlan) {
      drawClassroomFloor({ floor_index: activeFloorIndex, classrooms: classroomPlan.rooms ?? [] });
    } else if (showConfiguredLayers) {
      let drewClassroomLayer = false;
      for (const floor of classroomResult?.floors ?? []) {
        if (visibleLayerKeys.includes(`classroom-${floor.floor_index}`)) {
          drawClassroomFloor(floor);
          drewClassroomLayer = true;
        }
      }

      if (!drewClassroomLayer && activeFloor) {
        drawClassroomFloor(activeFloor);
      }
    }

    const boundary = siteResult.boundary ?? [];
    if (boundary.length > 0) {
      ctx.beginPath();
      boundary.forEach((point, index) => {
        const draw = projection.point(point);
        if (index === 0) {
          ctx.moveTo(draw.x, draw.y);
        } else {
          ctx.lineTo(draw.x, draw.y);
        }
      });
      ctx.closePath();
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 3;
      ctx.stroke();
    }

    const drawStairGroup = (cells, fillColor, strokeColor, prefix) => {
      (cells ?? []).forEach((stairCell, index) => {
        const center = projection.point([
          stairCell[0] * cell + cell / 2,
          stairCell[1] * cell + cell / 2,
        ]);

        ctx.save();
        ctx.beginPath();
        ctx.arc(center.x, center.y, 8, 0, Math.PI * 2);
        ctx.fillStyle = fillColor;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = strokeColor;
        ctx.stroke();
        ctx.restore();

        drawLabel(ctx, center.x, center.y - 18, `${prefix}${index + 1}`, strokeColor);
      });
    };

    drawStairGroup(stairsResult?.fixed_stairs, "#f59e0b", "#b45309", "F");
    drawStairGroup(stairsResult?.stairs, "#ef4444", "#991b1b", "S");
  };

  useEffect(() => {
    drawLayoutCanvas(canvasRef.current, {
      selectedPlanId: selectedClassroomPlanId,
      showConfiguredLayers: true,
    });
  }, [
    activeFloor,
    activeClassroomPlan,
    classroomResult,
    groundFloorResult,
    layerOptions.length,
    visibleLayerKeys,
    activeFloorIndex,
    selectedClassroomPlanId,
    cell,
    recommendedPlaygroundId,
    selectedPlayground,
    selectedPlaygroundId,
    siteResult,
    stairsResult,
    visibleCandidates,
  ]);

  const resetPlaygroundStage = () => {
    setPlaygroundCandidates([]);
    setPlaygroundCount(0);
    setRecommendedPlaygroundId(null);
    setSelectedPlaygroundId(null);
  };

  const resetStairsStage = () => {
    setStairsOptions([]);
    setSelectedStairsOptionId(null);
    setSelectedCorridorOptionId(null);
    setStairsResult(null);
    setOriginalStairsResult(null);
  };

  const resetClassroomStage = () => {
    setClassroomResult(null);
    setActiveFloorIndex(1);
  };

  const resetGroundFloorStage = () => {
    setGroundFloorResult(null);
    setVisibleLayerKeys((prev) => prev.filter((key) => key !== "ground"));
  };

  const handleParseSite = async () => {
    if (!file) {
      message.warning("请先选择一个 DXF 文件");
      return;
    }

    const formData = new FormData();
    formData.append("dxf", file);
    formData.append("cell", String(cell));
    formData.append("edge_top", String(edgeWeights.top));
    formData.append("edge_right", String(edgeWeights.right));
    formData.append("edge_bottom", String(edgeWeights.bottom));
    formData.append("edge_left", String(edgeWeights.left));

    setParsing(true);
    try {
      const data = await requestJson(`${API_BASE}/api/dxf`, {
        method: "POST",
        body: formData,
      });

      setSiteResult(data);
      resetPlaygroundStage();
      resetStairsStage();
      resetClassroomStage();
      resetGroundFloorStage();
      message.success("场地解析完成");
    } catch (error) {
      setSiteResult(null);
      resetPlaygroundStage();
      resetStairsStage();
      resetClassroomStage();
      resetGroundFloorStage();
      message.error(error.message || "场地解析失败");
    } finally {
      setParsing(false);
    }
  };

  const handleGeneratePlaygrounds = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    setGeneratingPlaygrounds(true);
    try {
      const data = await requestJson(`${API_BASE}/api/playgrounds`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          playground: playgroundParams,
        }),
      });

      setPlaygroundCandidates(data.candidates ?? []);
      setPlaygroundCount(data.count ?? 0);
      setRecommendedPlaygroundId(data.recommended_id ?? null);
      setSelectedPlaygroundId(data.recommended_id ?? data.candidates?.[0]?.id ?? null);
      resetStairsStage();
      resetClassroomStage();
      resetGroundFloorStage();
      message.success(`已生成 ${data.count ?? 0} 个操场候选，并标出推荐方案`);
    } catch (error) {
      resetPlaygroundStage();
      resetStairsStage();
      resetClassroomStage();
      resetGroundFloorStage();
      message.error(error.message || "操场候选生成失败");
    } finally {
      setGeneratingPlaygrounds(false);
    }
  };

  const handleGenerateStairs = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    if (!selectedPlayground) {
      message.warning("请先选中一个操场方案");
      return;
    }

    setGeneratingStairs(true);
    try {
      const data = await requestJson(`${API_BASE}/api/stairs`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          selected_playground: {
            origin: selectedPlayground.origin,
            w: selectedPlayground.w,
            h: selectedPlayground.h,
          },
          stairs: stairsParams,
        }),
      });

      const options = data.options ?? [data];
      const firstOption = options[0] ?? null;
      setStairsOptions(options);
      setSelectedStairsOptionId(firstOption?.id ?? null);
      setSelectedCorridorOptionId(firstOption?.corridors?.id ?? firstOption?.corridor_options?.[0]?.id ?? null);
      setStairsResult(firstOption);
      setOriginalStairsResult(null);
      resetClassroomStage();
      resetGroundFloorStage();
      message.success("楼梯与走廊方案生成完成");
    } catch (error) {
      resetStairsStage();
      resetClassroomStage();
      resetGroundFloorStage();
      message.error(error.message || "楼梯与走廊方案生成失败");
    } finally {
      setGeneratingStairs(false);
    }
  };

  const handleReduceStairs = async (mode = "preserve") => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    if (!selectedPlayground) {
      message.warning("请先选中一个操场方案");
      return;
    }

    if (!stairsResult) {
      message.warning("请先生成楼梯与走廊");
      return;
    }

    const rebuildCorridors = mode === "rebuild";
    const endpoint = rebuildCorridors ? "reduce-rebuild-corridors" : "reduce";

    try {
      const data = await requestJson(`${API_BASE}/api/stairs/${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          selected_playground: {
            origin: selectedPlayground.origin,
            w: selectedPlayground.w,
            h: selectedPlayground.h,
          },
          stairs_result: stairsResult,
          stairs: stairsParams,
        }),
      });

      setOriginalStairsResult((prev) => prev ?? stairsResult);
      setStairsResult(data);
      setStairsOptions((prev) => prev.map((option) => (option.id === selectedStairsOptionId ? data : option)));
      resetClassroomStage();
      resetGroundFloorStage();
      message.success(
        `${rebuildCorridors ? "楼梯间减半并重生成走廊" : "楼梯间减半"}完成：删除 ${
          data.debug?.removed_stair_count ?? 0
        } 个`
      );
    } catch (error) {
      message.error(error.message || (rebuildCorridors ? "楼梯间减半并重生成走廊失败" : "楼梯间减半失败"));
    }
  };

  const handleRestoreStairs = () => {
    if (!originalStairsResult) {
      message.warning("没有可恢复的原始楼梯方案");
      return;
    }

    setStairsResult(originalStairsResult);
    setStairsOptions((prev) => prev.map((option) => (option.id === selectedStairsOptionId ? originalStairsResult : option)));
    setOriginalStairsResult(null);
    resetClassroomStage();
    resetGroundFloorStage();
    message.success("已恢复减半前的楼梯与走廊方案");
  };

  const handleGenerateGroundFloor = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    setGeneratingGroundFloor(true);
    try {
      const data = await requestJson(`${API_BASE}/api/ground-floor`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          selected_playground: selectedPlayground
            ? { origin: selectedPlayground.origin, w: selectedPlayground.w, h: selectedPlayground.h }
            : null,
          stairs_result: stairsResult,
          ground_floor: groundFloorParams,
        }),
      });

      setGroundFloorResult(data);
      setVisibleLayerKeys((prev) => Array.from(new Set([...prev, "ground"])));
      message.success(`首层功能空间生成完成：${data.spaces?.length ?? 0} 个体块`);
    } catch (error) {
      setGroundFloorResult(null);
      message.error(error.message || "首层功能空间生成失败");
    } finally {
      setGeneratingGroundFloor(false);
    }
  };

  const handleGenerateClassrooms = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    if (!stairsResult) {
      message.warning("请先生成楼梯与走廊");
      return;
    }

    setGeneratingClassrooms(true);
    try {
      const data = await requestJson(`${API_BASE}/api/classrooms`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          selected_playground: selectedPlayground
            ? { origin: selectedPlayground.origin, w: selectedPlayground.w, h: selectedPlayground.h }
            : null,
          playground_edge_weights: playgroundEdgeWeights,
          stairs_result: stairsResult,
          floor_generation: {
            classroom: classroomParams,
            constraint_hooks: {
              reserved: classroomParams.reserved || {},
            },
          },
        }),
      });

      setClassroomResult(data);
      const firstGeneratedFloor = data.floors?.find((floor) => floor.generated)?.floor_index ?? 0;
      setActiveFloorIndex(firstGeneratedFloor);
      setSelectedClassroomPlanId(1);
      message.success("多层教室生成完成");
    } catch (error) {
      setClassroomResult(null);
      message.error(error.message || "教室生成失败");
    } finally {
      setGeneratingClassrooms(false);
    }
  };

  const handleExportRhino = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    setExportingRhino(true);
    try {
      const floorCount = Math.max(1, Number(classroomParams.floor_count) || classroomResult?.floors?.length || 1);
      const floorHeights = parseFloorHeights(floorHeightsText, floorCount);
      const selectedPlans = {};
      for (const floor of classroomResult?.floors ?? []) {
        if (floor.floor_index === Number(activeFloorIndex)) {
          selectedPlans[floor.floor_index] = selectedClassroomPlanId;
        }
      }

      const data = await requestJson(`${API_BASE}/api/export-rhino`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          cell_size: cell,
          floor_count: floorCount,
          floor_heights: floorHeights,
          playground_extrude_height: playgroundExtrudeHeight,
          selected_playground: selectedPlayground
            ? { origin: selectedPlayground.origin, w: selectedPlayground.w, h: selectedPlayground.h, name: "Playground" }
            : null,
          stairs_result: stairsResult,
          ground_floor_result: groundFloorResult,
          classroom_result: classroomResult,
          selected_classroom_plans: selectedPlans,
        }),
      });

      const downloadUrl = `${API_BASE}${data.download_url}`;
      window.open(downloadUrl, "_blank", "noopener,noreferrer");
      message.success("Rhino 3DM 已生成，正在打开下载链接");
    } catch (error) {
      message.error(error.message || "Rhino 3DM 导出失败");
    } finally {
      setExportingRhino(false);
    }
  };

  const siteStats = [
    {
      title: "有效网格",
      value: siteResult?.valid_cells?.length ?? 0,
    },
    {
      title: "边界点数",
      value: siteResult?.boundary?.length ?? 0,
    },
    {
      title: "权重范围",
      value: siteResult ? `${siteResult.cell_weights?.min ?? 0} - ${siteResult.cell_weights?.max ?? 0}` : "--",
    },
  ];

  const floorOptions = classroomResult?.floors?.map((item) => ({
    label: item.label,
    value: item.floor_index,
  }));

  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="brand">
          <div className="brand-mark">DXF</div>
          <div>
            <strong>场地生成工作台</strong>
            <span>React + Node + Python 协同计算</span>
          </div>
        </div>
        <Space className="header-tags" wrap>
          <Tag color="cyan">场地解析</Tag>
          <Tag color="blue">操场推荐</Tag>
          <Tag color="volcano">楼梯与走廊</Tag>
          <Tag color="purple">多层教室</Tag>
        </Space>
      </header>

      <main className="page-content">
        <section className="hero-section">
          <Space direction="vertical" size={18} style={{ width: "100%" }}>
            <Tag className="hero-kicker" bordered={false}>
              多阶段交互流程
            </Tag>
            <Title className="hero-title" level={1}>
              基于元胞自动机算法的建筑平面自动化生成程序
            </Title>
            <Paragraph className="hero-copy">
              当前版本(v1.0)会先根据操场内部格子的噪音权重和其他输入参数生成操场、教室、楼梯、走廊和其他功能空间，并保留后续多目标优化算法的升级接口。
            </Paragraph>

            <Row gutter={[16, 16]}>
              <Col xs={24} md={8}>
                <Card className="hero-card" bordered={false}>
                  <div className="hero-card-header">
                    <div>
                      <Text type="secondary">当前状态</Text>
                      <Title level={4}>生成进度</Title>
                    </div>
                    <div className="hero-card-icon">
                      <RadarChartOutlined />
                    </div>
                  </div>
                  <Steps direction="vertical" size="small" items={summaryItems} style={{ marginTop: 18 }} />
                </Card>
              </Col>

              <Col xs={24} md={16}>
                <Card className="hero-card" bordered={false}>
                  <Row gutter={[16, 16]}>
                    {siteStats.map((item) => (
                      <Col xs={24} sm={8} key={item.title}>
                        <Statistic title={item.title} value={item.value} />
                      </Col>
                    ))}
                  </Row>
                  <Space wrap style={{ marginTop: 18 }}>
                    <Tag icon={<HeatMapOutlined />} color="gold">
                      权重热力图
                    </Tag>
                    <Tag icon={<TrophyOutlined />} color="gold">
                      自动推荐最高噪音总和操场
                    </Tag>
                    <Tag icon={<ShareAltOutlined />} color="geekblue">
                      蓝色一格宽走廊自动连通楼梯
                    </Tag>
                    <Tag icon={<TableOutlined />} color="purple">
                      4 层教室生成并预留约束扩展口
                    </Tag>
                  </Space>
                </Card>
              </Col>
            </Row>
          </Space>
        </section>

        <section className="workspace-section">
          <Row gutter={[24, 24]} align="top">
            <Col xs={24} xl={9}>
              <Card
                className="panel-card"
                title="1. 场地解析"
                extra={<Tag color={siteResult ? "success" : "default"}>{siteResult ? "已完成" : "待解析"}</Tag>}
              >
                <Space direction="vertical" size={18} style={{ width: "100%" }}>
                  <Dragger
                    className="upload-panel"
                    multiple={false}
                    accept=".dxf"
                    fileList={fileList}
                    beforeUpload={(nextFile) => {
                      setFile(nextFile);
                      setFileList([nextFile]);
                      return false;
                    }}
                    onRemove={() => {
                      setFile(null);
                      setFileList([]);
                    }}
                  >
                    <p className="ant-upload-drag-icon">
                      <InboxOutlined />
                    </p>
                    <p className="ant-upload-text">拖入或点击选择 DXF 文件</p>
                    <p className="ant-upload-hint">上传后会生成边界、有效网格和噪音权重热力图</p>
                  </Dragger>

                  <div className="field-block">
                    <Text strong>CELL 尺寸</Text>
                    <InputNumber
                      className="full-width"
                      min={1}
                      step={100}
                      value={cell}
                      onChange={(value) => setCell(toNumber(value, 3000))}
                    />
                  </div>

                  <Row gutter={[12, 12]}>
                    {[
                      ["top", "北侧道路噪音(db)"],
                      ["right", "东侧道路噪音(db)"],
                      ["bottom", "南侧道路噪音(db)"],
                      ["left", "西侧道路噪音(db)"],
                    ].map(([key, label]) => (
                      <Col xs={24} sm={12} key={key}>
                        <div className="field-block">
                          <Text strong>{label}</Text>
                          <InputNumber
                            className="full-width"
                            value={edgeWeights[key]}
                            onChange={(value) =>
                              setEdgeWeights((prev) => ({
                                ...prev,
                                [key]: toNumber(value, prev[key]),
                              }))
                            }
                          />
                        </div>
                      </Col>
                    ))}
                  </Row>

                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={parsing}
                    icon={<CheckCircleOutlined />}
                    onClick={handleParseSite}
                  >
                    解析场地
                  </Button>
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="2. 操场候选与推荐"
                extra={<Tag color={playgroundCount > 0 ? "processing" : "default"}>{playgroundCount > 0 ? `${playgroundCount} 个候选` : "待生成"}</Tag>}
              >
                <Space direction="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>宽度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={playgroundParams.width}
                          onChange={(value) => {
                            setPlaygroundParams((prev) => ({ ...prev, width: toNumber(value, prev.width) }));
                            resetStairsStage();
                            resetClassroomStage();
                          }}
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>高度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={playgroundParams.height}
                          onChange={(value) => {
                            setPlaygroundParams((prev) => ({ ...prev, height: toNumber(value, prev.height) }));
                            resetStairsStage();
                            resetClassroomStage();
                          }}
                        />
                      </div>
                    </Col>
                  </Row>

                  <Row gutter={[12, 12]}>
                    {[
                      ["top", "操场北边噪音(db)"],
                      ["right", "操场东边噪音(db)"],
                      ["bottom", "操场南边噪音(db)"],
                      ["left", "操场西边噪音(db)"],
                    ].map(([key, label]) => (
                      <Col xs={24} sm={12} key={key}>
                        <div className="field-block">
                          <Text strong>{label}</Text>
                          <InputNumber
                            className="full-width"
                            value={playgroundEdgeWeights[key]}
                            onChange={(value) => {
                              setPlaygroundEdgeWeights((prev) => ({
                                ...prev,
                                [key]: toNumber(value, prev[key]),
                              }));
                              resetClassroomStage();
                            }}
                          />
                        </div>
                      </Col>
                    ))}
                  </Row>

                  <div className="switch-row">
                    <div>
                      <Text strong>允许旋转</Text>
                      <div>
                        <Text type="secondary">同时尝试宽高互换的操场摆放</Text>
                      </div>
                    </div>
                    <Switch
                      checked={playgroundParams.allow_rotate}
                      onChange={(checked) => {
                        setPlaygroundParams((prev) => ({ ...prev, allow_rotate: checked }));
                        resetStairsStage();
                        resetClassroomStage();
                      }}
                    />
                  </div>

                  <div className="switch-row">
                    <div>
                      <Text strong>必须贴边</Text>
                      <div>
                        <Text type="secondary">只保留贴到场地边缘的候选操场</Text>
                      </div>
                    </div>
                    <Switch
                      checked={playgroundParams.must_attach_edge}
                      onChange={(checked) => {
                        setPlaygroundParams((prev) => ({ ...prev, must_attach_edge: checked }));
                        resetStairsStage();
                        resetClassroomStage();
                      }}
                    />
                  </div>

                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingPlaygrounds}
                    icon={<ApartmentOutlined />}
                    onClick={handleGeneratePlaygrounds}
                  >
                    生成操场候选与推荐
                  </Button>

                  <Space wrap>
                    <Tag color="gold">推荐方案：{recommendedPlaygroundId ? `方案 ${recommendedPlaygroundId}` : "暂无"}</Tag>
                    <Tag color="blue">总数：{playgroundCount}</Tag>
                  </Space>

                  {playgroundCandidates.length === 0 ? (
                    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有操场候选" />
                  ) : (
                    <div className="candidate-list">
                      <List
                        dataSource={playgroundCandidates}
                        renderItem={(item) => {
                          const selected = item.id === selectedPlaygroundId;
                          const recommended = item.id === recommendedPlaygroundId;
                          return (
                            <List.Item
                              className={`candidate-item ${selected ? "candidate-item-selected" : ""}`}
                              onClick={() => {
                                setSelectedPlaygroundId(item.id);
                                resetStairsStage();
                                resetClassroomStage();
                              }}
                              style={{ cursor: "pointer" }}
                            >
                              <Space direction="vertical" size={6} style={{ width: "100%" }}>
                                <Space wrap>
                                  <Tag color={selected ? "success" : "default"}>方案 {item.id}</Tag>
                                  {recommended ? <Tag color="gold">推荐</Tag> : null}
                                  {item.attached_edge ? <Tag color="processing">贴边</Tag> : <Tag>非贴边</Tag>}
                                </Space>
                                <Text strong>
                                  origin = ({item.origin[0]}, {item.origin[1]})
                                </Text>
                                <Text type="secondary">
                                  尺寸 = {item.w} × {item.h}，覆盖 {item.cells?.length ?? 0} 个网格
                                </Text>
                                <Text type="secondary">噪音权重总和 = {item.noise_score ?? 0}</Text>
                              </Space>
                            </List.Item>
                          );
                        }}
                      />
                    </div>
                  )}
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="3. 楼梯与走廊"
                extra={<Tag color={stairsResult ? "volcano" : "default"}>{stairsResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space direction="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>方案数量</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          max={20}
                          value={stairsParams.option_count}
                          onChange={(value) =>
                            setStairsParams((prev) => ({ ...prev, option_count: toNumber(value, prev.option_count) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>最小间距</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={stairsParams.min_dist_cells}
                          onChange={(value) =>
                            setStairsParams((prev) => ({ ...prev, min_dist_cells: toNumber(value, prev.min_dist_cells) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>最大邻近距离</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={stairsParams.max_neighbor_dist}
                          onChange={(value) =>
                            setStairsParams((prev) => ({ ...prev, max_neighbor_dist: toNumber(value, prev.max_neighbor_dist) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>边界缓冲</Text>
                        <InputNumber
                          className="full-width"
                          min={0}
                          value={stairsParams.min_edge_buffer}
                          onChange={(value) =>
                            setStairsParams((prev) => ({ ...prev, min_edge_buffer: toNumber(value, prev.min_edge_buffer) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24}>
                      <div className="field-block">
                        <Text strong>采样步长</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={stairsParams.step}
                          onChange={(value) => setStairsParams((prev) => ({ ...prev, step: toNumber(value, prev.step) }))}
                        />
                      </div>
                    </Col>
                  </Row>

                  {selectedPlayground ? (
                    <Tag color="success">
                      当前操场：origin ({selectedPlayground.origin[0]}, {selectedPlayground.origin[1]})，尺寸 {selectedPlayground.w} × {selectedPlayground.h}
                    </Tag>
                  ) : (
                    <Tag>请先选中一个操场方案</Tag>
                  )}

                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingStairs}
                    icon={<RiseOutlined />}
                    onClick={handleGenerateStairs}
                  >
                    生成楼梯与走廊
                  </Button>

                  {stairsOptions.length > 1 ? (
                    <div className="field-block">
                      <Text strong>楼梯方案</Text>
                      <Select
                        className="full-width"
                        value={selectedStairsOptionId}
                        options={stairsOptions.map((option) => ({
                          value: option.id,
                          label: `方案 ${option.id}：${option.all_stairs?.length ?? 0} 个楼梯`,
                        }))}
                        onChange={(value) => {
                          const option = stairsOptions.find((item) => item.id === value) ?? stairsOptions[0] ?? null;
                          setSelectedStairsOptionId(value);
                          setStairsResult(option);
                          setSelectedCorridorOptionId(option?.corridors?.id ?? option?.corridor_options?.[0]?.id ?? null);
                          setOriginalStairsResult(null);
                          resetClassroomStage();
                          resetGroundFloorStage();
                        }}
                      />
                    </div>
                  ) : null}

                  {stairsResult?.corridor_options?.length > 1 ? (
                    <div className="field-block">
                      <Text strong>走廊方案</Text>
                      <Select
                        className="full-width"
                        value={selectedCorridorOptionId}
                        options={stairsResult.corridor_options.map((option) => ({
                          value: option.id,
                          label: `方案 ${option.id}/${option.solution_count ?? stairsResult.corridor_options.length}：${option.count ?? 0} 格走廊`,
                        }))}
                        onChange={(value) => {
                          const corridor = stairsResult.corridor_options.find((item) => item.id === value) ?? stairsResult.corridor_options[0];
                          const next = { ...stairsResult, corridors: corridor };
                          setSelectedCorridorOptionId(value);
                          setStairsResult(next);
                          setStairsOptions((prev) => prev.map((option) => (option.id === selectedStairsOptionId ? next : option)));
                          resetClassroomStage();
                          resetGroundFloorStage();
                        }}
                      />
                    </div>
                  ) : null}
                  <Space.Compact block>
                    <Button
                      block
                      disabled={!stairsResult || Boolean(stairsResult?.debug?.reduced_stairs)}
                      onClick={() => handleReduceStairs("preserve")}
                    >
                      楼梯间减半
                    </Button>
                    <Button
                      block
                      disabled={!stairsResult || Boolean(stairsResult?.debug?.reduced_stairs)}
                      onClick={() => handleReduceStairs("rebuild")}
                    >
                      减半并重生成走廊
                    </Button>
                    <Button block disabled={!originalStairsResult} onClick={handleRestoreStairs}>
                      恢复原方案
                    </Button>
                  </Space.Compact>

                  {stairsResult?.debug?.reduced_stairs ? (
                    <Tag color="magenta">
                      已删除 {stairsResult.debug.removed_stair_count ?? 0} 个楼梯间，
                      {stairsResult.debug.corridor_rebuilt_after_reduce ? "走廊已重生成" : "原走廊保留"}，非尽端沿走廊邻居限制{" "}
                      {formatLength(stairsResult.debug.neighbor_distance_limit)}
                    </Tag>
                  ) : null}

                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={6}>
                      <Statistic title="固定楼梯" value={stairsResult?.fixed_stairs?.length ?? 0} />
                    </Col>
                    <Col xs={24} sm={6}>
                      <Statistic title="枚举楼梯" value={stairsResult?.stairs?.length ?? 0} />
                    </Col>
                    <Col xs={24} sm={6}>
                      <Statistic title="走廊格数" value={stairsResult?.corridors?.count ?? 0} />
                    </Col>
                    <Col xs={24} sm={6}>
                      <Statistic title="走廊段数" value={stairsResult?.corridors?.paths?.length ?? 0} />
                    </Col>
                  </Row>
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="4. 多层教室生成"
                extra={<Tag color={classroomResult ? "purple" : "default"}>{classroomResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space direction="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>楼层数</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.floor_count}
                          onChange={(value) => setClassroomParams((prev) => ({ ...prev, floor_count: toNumber(value, prev.floor_count) }))}
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>每层教室数</Text>
                        <InputNumber
                          className="full-width"
                          min={0}
                          value={classroomParams.count_per_floor}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({ ...prev, count_per_floor: toNumber(value, prev.count_per_floor) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>规格 A 宽度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.room_width}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({
                              ...prev,
                              room_width: toNumber(value, prev.room_width),
                              room_size: toNumber(value, prev.room_width),
                            }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>规格 A 高度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.room_height}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({ ...prev, room_height: toNumber(value, prev.room_height) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>规格 B 宽度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.room_width_b}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({ ...prev, room_width_b: toNumber(value, prev.room_width_b) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>规格 B 高度</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.room_height_b}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({ ...prev, room_height_b: toNumber(value, prev.room_height_b) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>CA 迭代轮数</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.iterations}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({ ...prev, iterations: toNumber(value, prev.iterations) }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>走廊接触最小值</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={classroomParams.corridor_contact_min}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({
                              ...prev,
                              corridor_contact_min: toNumber(value, prev.corridor_contact_min),
                            }))
                          }
                        />
                      </div>
                    </Col>
                    <Col xs={24}>
                      <div className="field-block">
                        <Text strong>单侧走廊邻接</Text>
                        <Switch
                          checkedChildren="开启"
                          unCheckedChildren="关闭"
                          checked={classroomParams.single_loaded_corridor}
                          onChange={(checked) =>
                            setClassroomParams((prev) => ({
                              ...prev,
                              single_loaded_corridor: checked,
                            }))
                          }
                        />
                      </div>
                    </Col>
                  </Row>

                  <Space wrap>
                    <Tag color="purple">楼层数可调</Tag>
                    <Tag>教室尺寸允许 A/B 两种宽 × 高组合</Tag>
                    <Tag>仅一条长边贴走廊</Tag>
                    {classroomParams.single_loaded_corridor ? <Tag color="magenta">同一走廊格禁止双侧贴教室</Tag> : null}
                    <Tag>不与操场区域重叠</Tag>
                    <Tag>背走廊长边 6 格内不放其他教室</Tag>
                    <Tag>仅在 2F 以上生成</Tag>
                    <Tag>已预留跨层约束升级接口</Tag>
                  </Space>

                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingClassrooms}
                    icon={<TableOutlined />}
                    onClick={handleGenerateClassrooms}
                  >
                    生成多层教室
                  </Button>

                  {classroomResult?.floors?.length ? (
                    <Segmented
                      block
                      options={floorOptions}
                      value={activeFloorIndex}
                      onChange={(value) => {
                        setActiveFloorIndex(Number(value));
                        setSelectedClassroomPlanId(1);
                      }}
                    />
                  ) : null}
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="5. 建筑首层功能空间"
                extra={<Tag color={groundFloorResult ? "cyan" : "default"}>{groundFloorResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space direction="vertical" size={16} style={{ width: "100%" }}>
                  <Row gutter={[10, 10]}>
                    {defaultGroundFloorUnits.map((unit) => (
                      <Col xs={24} sm={12} key={unit.key}>
                        <Card size="small" title={unit.name}>
                          <Row gutter={[8, 8]}>
                            <Col span={12}>
                              <InputNumber
                                className="full-width"
                                min={1}
                                addonBefore="宽"
                                value={groundFloorParams.units[unit.key]?.width}
                                onChange={(value) =>
                                  setGroundFloorParams((prev) => ({
                                    ...prev,
                                    units: {
                                      ...prev.units,
                                      [unit.key]: {
                                        ...prev.units[unit.key],
                                        width: toNumber(value, unit.width),
                                      },
                                    },
                                  }))
                                }
                              />
                            </Col>
                            <Col span={12}>
                              <InputNumber
                                className="full-width"
                                min={1}
                                addonBefore="高"
                                value={groundFloorParams.units[unit.key]?.height}
                                onChange={(value) =>
                                  setGroundFloorParams((prev) => ({
                                    ...prev,
                                    units: {
                                      ...prev.units,
                                      [unit.key]: {
                                        ...prev.units[unit.key],
                                        height: toNumber(value, unit.height),
                                      },
                                    },
                                  }))
                                }
                              />
                            </Col>
                          </Row>
                        </Card>
                      </Col>
                    ))}
                  </Row>
                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <InputNumber
                        className="full-width"
                        min={1}
                        addonBefore="随机尝试"
                        value={groundFloorParams.attempts}
                        onChange={(value) => setGroundFloorParams((prev) => ({ ...prev, attempts: toNumber(value, prev.attempts) }))}
                      />
                    </Col>
                  </Row>
                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingGroundFloor}
                    icon={<ApartmentOutlined />}
                    onClick={handleGenerateGroundFloor}
                  >
                    随机生成首层功能空间
                  </Button>
                  {groundFloorResult?.failed_units?.length ? (
                    <Tag color="warning">未放置：{groundFloorResult.failed_units.map((item) => item.name).join("、")}</Tag>
                  ) : null}
                </Space>
              </Card>

            </Col>

            <Col xs={24} xl={15}>
              <Card className="panel-card result-card" title="结果总览">
                {siteResult ? (
                  <Space direction="vertical" size={18} style={{ width: "100%" }}>
                    <div className="field-block">
                      <Text strong>主显示区缩放</Text>
                      <Slider
                        min={0.6}
                        max={2}
                        step={0.1}
                        value={canvasZoom}
                        onChange={(value) => setCanvasZoom(value)}
                      />
                    </div>

                    <div className="canvas-frame">
                      <div className="canvas-scroll">
                        <canvas
                          ref={canvasRef}
                          width={CANVAS_SIZE}
                          height={CANVAS_SIZE}
                          style={{ width: `${Math.round(canvasZoom * 100)}%`, maxWidth: `${Math.round(canvasZoom * 900)}px` }}
                        />
                      </div>
                    </div>

                    {activeFloor?.plan_options?.length ? (
                      <div className="field-block">
                        <Text strong>教室布局候选方案</Text>
                        <Space wrap>
                          {activeFloor.plan_options.slice(0, 10).map((plan) => (
                            <Button
                              key={plan.id}
                              type={selectedClassroomPlanId === plan.id ? "primary" : "default"}
                              onClick={() => setSelectedClassroomPlanId(plan.id)}
                            >
                              方案 {plan.id}
                            </Button>
                          ))}
                        </Space>
                        {activeClassroomPlan ? (
                          <Text type="secondary">
                            当前方案 {activeClassroomPlan.id}：{activeClassroomPlan.count} 间，噪音{" "}
                            {Math.round(activeClassroomPlan.noise_score_sum ?? 0)}，连接走廊{" "}
                            {formatLength(activeClassroomPlan.corridor_connection_length)}
                          </Text>
                        ) : null}
                      </div>
                    ) : null}

                    {layerOptions.length ? (
                      <div className="field-block">
                        <Text strong>叠加显示楼层</Text>
                        <Space wrap>
                          {layerOptions.map((option) => (
                            <Switch
                              key={option.value}
                              checkedChildren={option.label}
                              unCheckedChildren={option.label}
                              checked={visibleLayerKeys.includes(option.value)}
                              onChange={(checked) =>
                                setVisibleLayerKeys((prev) =>
                                  checked ? Array.from(new Set([...prev, option.value])) : prev.filter((item) => item !== option.value),
                                )
                              }
                            />
                          ))}
                        </Space>
                      </div>
                    ) : null}

                    <Row gutter={[12, 12]}>
                      <Col xs={24} md={16}>
                        <div className="field-block">
                          <Text strong>每层层高</Text>
                          <Input
                            value={floorHeightsText}
                            onChange={(event) => setFloorHeightsText(event.target.value)}
                            placeholder="例如：4500, 3600, 3600, 3600"
                          />
                        </div>
                      </Col>
                      <Col xs={24} md={8}>
                        <div className="field-block">
                          <Text strong>操场体块高度</Text>
                          <InputNumber
                            className="full-width"
                            min={1}
                            value={playgroundExtrudeHeight}
                            onChange={(value) => setPlaygroundExtrudeHeight(toNumber(value, 300))}
                          />
                        </div>
                      </Col>
                    </Row>

                    <Button
                      type="primary"
                      size="large"
                      icon={<DownloadOutlined />}
                      loading={exportingRhino}
                      disabled={!siteResult}
                      onClick={handleExportRhino}
                    >
                      导出 Rhino 3DM 模型
                    </Button>

                    <Space wrap>
                      <Tag color="gold">热力图：网格权重</Tag>
                      <Tag color="gold">金框：推荐操场</Tag>
                      <Tag color="success">绿框：当前操场</Tag>
                      <Tag color="geekblue">蓝色格子：走廊</Tag>
                      <Tag color="orange">F：固定楼梯</Tag>
                      <Tag color="red">S：枚举楼梯</Tag>
                      <Tag color="purple">彩色块：当前楼层教室</Tag>
                      {classroomResult?.debug?.playground_noise_enabled ? <Tag color="magenta">热力图已叠加操场噪音</Tag> : null}
                    </Space>

                    <Row gutter={[16, 16]}>
                      <Col xs={24} md={12}>
                        <Card size="small" title="场地与操场">
                          <Space direction="vertical" size={6}>
                            <Text>边界点数：{siteResult.boundary?.length ?? 0}</Text>
                            <Text>有效网格：{siteResult.valid_cells?.length ?? 0}</Text>
                            <Text>
                              权重范围：{siteResult.cell_weights?.min ?? 0} - {siteResult.cell_weights?.max ?? 0}
                            </Text>
                            <Text>推荐操场：{recommendedPlaygroundId ? `方案 ${recommendedPlaygroundId}` : "暂无"}</Text>
                            <Text>当前操场：{selectedPlaygroundId ? `方案 ${selectedPlaygroundId}` : "未选择"}</Text>
                          </Space>
                        </Card>
                      </Col>
                      <Col xs={24} md={12}>
                        <Card size="small" title="楼梯、走廊与教室">
                          <Space direction="vertical" size={6}>
                            <Text>固定楼梯数：{stairsResult?.debug?.fixed_stair_count ?? 0}</Text>
                            <Text>走廊格数：{stairsResult?.debug?.corridor_cell_count ?? 0}</Text>
                            <Text>当前楼层：{activeFloor?.label ?? "--"}</Text>
                            <Text>当前楼层教室数：{activeFloor?.count ?? 0}</Text>
                            <Text>候选教室总数：{classroomResult?.debug?.ranked_candidate_count ?? 0}</Text>
                          </Space>
                        </Card>
                      </Col>
                    </Row>

                    <Card size="small" title="楼层教室详情">
                      {classroomResult?.floors?.length ? (
                        <Space direction="vertical" size={8} style={{ width: "100%" }}>
                          {classroomResult.floors.map((floor) => (
                            <Text key={floor.floor_index}>
                              {floor.label}：{floor.generated ? `${floor.count} 个教室` : "本层不生成教室"}
                            </Text>
                          ))}
                          {activeFloor ? (
                            <>
                              <Text type="secondary">
                                当前显示 {activeFloor.label}，噪音总和 {Math.round(activeFloor.noise_score_sum ?? 0)}，被上一层同位阻挡候选{" "}
                                {activeFloor.ca_debug?.blocked_by_previous_floor ?? 0}
                              </Text>
                              {activeFloor.plan_options?.length ? (
                                <Space wrap>
                                  {activeFloor.plan_options.map((option) => (
                                    <Tag key={option.id} color={option.id === 1 ? "purple" : "default"}>
                                      方案 {option.id}：{option.count} 间，噪音 {Math.round(option.noise_score_sum ?? 0)}，走廊{" "}
                                      {formatLength(option.corridor_connection_length)}
                                    </Tag>
                                  ))}
                                </Space>
                              ) : null}
                            </>
                          ) : null}
                        </Space>
                      ) : (
                        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有生成教室" />
                      )}
                    </Card>
                  </Space>
                ) : (
                  <Empty description="先上传 DXF 并完成场地解析，画布会在这里显示" />
                )}
              </Card>
            </Col>
          </Row>
        </section>
      </main>
    </div>
  );
}

export default App;





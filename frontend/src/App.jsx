import { useEffect, useMemo, useRef, useState } from "react";
import {
  AimOutlined,
  ApartmentOutlined,
  CheckCircleOutlined,
  DownloadOutlined,
  HeatMapOutlined,
  InboxOutlined,
  PlayCircleOutlined,
  RadarChartOutlined,
  RiseOutlined,
  ShareAltOutlined,
  TableOutlined,
  TrophyOutlined,
} from "@ant-design/icons";
import {
  Button,
  Card,
  Collapse,
  Col,
  Empty,
  InputNumber,
  Row,
  Segmented,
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

// 同源部署（nginx 反代）时把 VITE_API_BASE 显式设为空字符串；
// 未设置时回落到本地开发地址
const API_BASE = (import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:5000").replace(/\/+$/, "");
const CANVAS_SIZE = 900;
const CANDIDATE_DISPLAY_LIMIT = 12;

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

function toBackendPlaygroundParams(params) {
  return {
    ...params,
    width: params.height,
    height: params.width,
  };
}

function getDisplayPlaygroundSize(playground) {
  if (!playground) return { width: 0, height: 0 };
  return {
    width: playground.h,
    height: playground.w,
  };
}

const defaultStairsParams = {
  count: 3,
  min_dist_cells: 35,
  max_neighbor_dist: 40,
  group_vertical_gap_m: 35,
  group_horizontal_gap_m: 40,
  min_edge_buffer: 3,
  step: 1,
  seed: 1,
};

const defaultClassroomParams = {
  floor_counts: {
    0: 0,
    1: 20,
    2: 20,
    3: 20,
  },
  max_corridor_distance: 5,
  min_edge_buffer: 2,
  reserved: {},
};

const defaultSchemeSeed = 1;
const SCHEME_BATCH_SIZE = 10;
const DEFAULT_CLASS_SIZE = 45;
const ACCESSIBLE_ACTIVITY_DISTANCE_LIMIT = 12;
const CELL_SIZE_M = 4;
const CELL_AREA_M2 = CELL_SIZE_M * CELL_SIZE_M;

const defaultClassroomCountByFloor = {
  0: 0,
  1: 20,
  2: 20,
  3: 20,
};

const classroomFloorInputs = [
  { floorIndex: 0, label: "1F 教室数" },
  { floorIndex: 1, label: "2F 教室数" },
  { floorIndex: 2, label: "3F 教室数" },
  { floorIndex: 3, label: "4F 教室数" },
];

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

const classroomPalette = [
  "rgba(244, 114, 182, 0.48)",
  "rgba(168, 85, 247, 0.48)",
  "rgba(34, 197, 94, 0.48)",
  "rgba(249, 115, 22, 0.48)",
];

const classroomStroke = ["#be185d", "#7e22ce", "#15803d", "#c2410c"];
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

const activityPalette = ["rgba(14, 165, 233, 0.48)", "rgba(20, 184, 166, 0.48)"];
const activityStroke = ["#0369a1", "#0f766e"];
const walkwayPalette = ["rgba(236, 72, 153, 0.58)", "rgba(124, 58, 237, 0.58)"];
const walkwayStroke = ["#be185d", "#6d28d9"];

function toNumber(value, fallback) {
  const next = Number(value);
  return Number.isFinite(next) ? next : fallback;
}

function toPositiveInteger(value, fallback) {
  const next = Number(value);
  if (!Number.isFinite(next)) {
    return fallback;
  }
  return Math.max(1, Math.floor(next));
}

function cellKey(cell) {
  return `${cell[0]},${cell[1]}`;
}

function getFloorRooms(floor, selectedPlanId = 1) {
  if (!floor) {
    return [];
  }
  const plan = floor.plan_options?.find((item) => item.id === Number(selectedPlanId)) || floor.plan_options?.[0] || null;
  return plan?.rooms ?? floor.rooms ?? floor.classrooms ?? [];
}

function collectFloorCells(floor, selectedPlanId = 1) {
  const cells = new Map();
  getFloorRooms(floor, selectedPlanId).forEach((room) => {
    room.cells?.forEach((cell) => {
      cells.set(cellKey(cell), cell);
    });
  });
  return cells;
}

function collectFloorCellKeys(floor, selectedPlanId = 1) {
  const keys = new Set();
  getFloorRooms(floor, selectedPlanId).forEach((room) => {
    room.cells?.forEach((cell) => keys.add(cellKey(cell)));
  });
  return keys;
}

function buildActivitySpaces(classroomResult, selectedPlanId = 1) {
  const floors = classroomResult?.floors ?? [];
  const floor2 = floors.find((floor) => floor.floor_index === 1);
  const floor3 = floors.find((floor) => floor.floor_index === 2);
  const floor4 = floors.find((floor) => floor.floor_index === 3);
  const pairs = [
    { floorIndex: 2, label: "3F 活动空间", baseFloor: floor2, overlapFloor: floor3 },
    { floorIndex: 3, label: "4F 活动空间", baseFloor: floor3, overlapFloor: floor4 },
  ];

  return pairs.map((pair) => {
    const overlapCells = collectFloorCellKeys(pair.overlapFloor, selectedPlanId);
    const units = getFloorRooms(pair.baseFloor, selectedPlanId)
      .map((room, index) => {
        const cells = (room.cells ?? [])
          .filter((cell) => !overlapCells.has(cellKey(cell)))
          .sort((a, b) => a[1] - b[1] || a[0] - b[0]);
        return {
          id: index + 1,
          source_room_id: room.id,
          origin: room.origin,
          width: room.width,
          height: room.height,
          cells,
          count: cells.length,
        };
      })
      .filter((unit) => unit.cells.length > 0);
    const cells = Array.from(
      new Map(units.flatMap((unit) => unit.cells.map((cell) => [cellKey(cell), cell]))).values(),
    ).sort((a, b) => a[1] - b[1] || a[0] - b[0]);
    return {
      floor_index: pair.floorIndex,
      label: pair.label,
      cells,
      units,
      count: cells.length,
      unit_count: units.length,
      generated: cells.length > 0,
    };
  });
}

function gridDistance(cellA, cellB) {
  return Math.hypot(Number(cellA?.[0] ?? 0) - Number(cellB?.[0] ?? 0), Number(cellA?.[1] ?? 0) - Number(cellB?.[1] ?? 0));
}

function distanceBetweenCellSets(cellsA, cellsB) {
  if (!cellsA?.length || !cellsB?.length) {
    return null;
  }

  let best = Infinity;
  for (const cellA of cellsA) {
    for (const cellB of cellsB) {
      best = Math.min(best, gridDistance(cellA, cellB));
    }
  }
  return Number.isFinite(best) ? best : null;
}

function cellSetFromCells(cells) {
  return new Set((cells ?? []).map(cellKey));
}

function uniqueCells(cells) {
  return Array.from(new Map((cells ?? []).map((cell) => [cellKey(cell), cell])).values());
}

function cellNeighbors([i, j]) {
  return [
    [i + 1, j],
    [i - 1, j],
    [i, j + 1],
    [i, j - 1],
  ];
}

function cellSetsTouchOrOverlap(cellsA, cellsB) {
  const keysB = cellsB instanceof Set ? cellsB : cellSetFromCells(cellsB);
  for (const cell of cellsA ?? []) {
    if (keysB.has(cellKey(cell)) || cellNeighbors(cell).some((neighbor) => keysB.has(cellKey(neighbor)))) {
      return true;
    }
  }
  return false;
}

function shortestNetworkPathBetweenCellSets(cellsA, cellsB, networkCells) {
  if (!cellsA?.length || !cellsB?.length) {
    return null;
  }

  const passableCells = uniqueCells([...(networkCells ?? []), ...cellsA, ...cellsB]);
  const passableByKey = new Map(passableCells.map((cell) => [cellKey(cell), cell]));
  const goalKeys = cellSetFromCells(cellsB);
  const queue = [];
  const parents = new Map();

  for (const start of cellsA) {
    const key = cellKey(start);
    if (!passableByKey.has(key) || parents.has(key)) {
      continue;
    }
    queue.push(start);
    parents.set(key, null);
    if (goalKeys.has(key)) {
      return [start];
    }
  }

  for (let cursor = 0; cursor < queue.length; cursor += 1) {
    const current = queue[cursor];
    const currentKey = cellKey(current);
    for (const neighbor of cellNeighbors(current)) {
      const neighborKey = cellKey(neighbor);
      if (!passableByKey.has(neighborKey) || parents.has(neighborKey)) {
        continue;
      }
      parents.set(neighborKey, currentKey);
      if (goalKeys.has(neighborKey)) {
        const path = [passableByKey.get(neighborKey)];
        let key = neighborKey;
        while (parents.get(key) !== null) {
          key = parents.get(key);
          path.push(passableByKey.get(key));
        }
        return path.reverse();
      }
      queue.push(passableByKey.get(neighborKey));
    }
  }

  return null;
}

function countPathTurns(path) {
  if (!path || path.length < 3) {
    return 0;
  }

  let turns = 0;
  for (let index = 2; index < path.length; index += 1) {
    const prev = path[index - 2];
    const current = path[index - 1];
    const next = path[index];
    const directionA = [current[0] - prev[0], current[1] - prev[1]];
    const directionB = [next[0] - current[0], next[1] - current[1]];
    if (directionA[0] !== directionB[0] || directionA[1] !== directionB[1]) {
      turns += 1;
    }
  }
  return turns;
}

function average(values) {
  const usable = values.filter((value) => Number.isFinite(value));
  return usable.length ? usable.reduce((sum, value) => sum + value, 0) / usable.length : null;
}

function activityUnitTouches(unitA, unitB) {
  const cellsB = new Set((unitB.cells ?? []).map(cellKey));
  for (const [i, j] of unitA.cells ?? []) {
    const neighbors = [
      [i + 1, j],
      [i - 1, j],
      [i, j + 1],
      [i, j - 1],
    ];
    if (neighbors.some((cell) => cellsB.has(cellKey(cell)))) {
      return true;
    }
  }
  return false;
}

function getWalkwayNetworkCells(walkwayFloor) {
  return walkwayFloor?.network_cells?.length ? walkwayFloor.network_cells : walkwayFloor?.cells ?? [];
}

function countOpenClassroomBoundary(rooms, openCells) {
  const classroomKeys = cellSetFromCells(rooms.flatMap((room) => room.cells ?? []));
  const openKeys = openCells instanceof Set ? openCells : cellSetFromCells(openCells);
  let openBoundary = 0;
  let totalBoundary = 0;

  for (const room of rooms) {
    for (const cell of room.cells ?? []) {
      for (const neighbor of cellNeighbors(cell)) {
        const neighborKey = cellKey(neighbor);
        if (!classroomKeys.has(neighborKey)) {
          totalBoundary += 1;
          if (openKeys.has(neighborKey)) {
            openBoundary += 1;
          }
        }
      }
    }
  }

  return { openBoundary, totalBoundary };
}

function calculateActivityShadeCoverageRate(classroomResult, activityResult, selectedPlanId = 1) {
  const thirdFloorActivity = activityResult?.floors?.find((floor) => floor.floor_index === 2);
  const fourthFloorActivity = activityResult?.floors?.find((floor) => floor.floor_index === 3);
  const fourthFloorClassrooms = classroomResult?.floors?.find((floor) => floor.floor_index === 3);
  const fourthFloorClassroomKeys = collectFloorCellKeys(fourthFloorClassrooms, selectedPlanId);
  const thirdFloorActivityCells = uniqueCells(thirdFloorActivity?.cells ?? []);
  const fourthFloorActivityCells = uniqueCells(fourthFloorActivity?.cells ?? []);
  const totalActivityArea = thirdFloorActivityCells.length + fourthFloorActivityCells.length;

  if (!totalActivityArea) {
    return null;
  }

  const coveredThirdFloorActivityArea = thirdFloorActivityCells.filter((cell) => fourthFloorClassroomKeys.has(cellKey(cell))).length;
  return coveredThirdFloorActivityArea / totalActivityArea;
}

function calculateActivityFloorMetrics(classroomFloor, activityFloor, selectedPlanId = 1, walkwayFloor = null) {
  const rooms = getFloorRooms(classroomFloor, selectedPlanId).filter((room) => room.cells?.length);
  const activityUnits = (activityFloor?.units ?? []).filter((unit) => unit.cells?.length);
  const activityCells = activityFloor?.cells ?? [];
  const activityKeys = cellSetFromCells(activityCells);
  const networkCells = getWalkwayNetworkCells(walkwayFloor);
  const networkKeys = cellSetFromCells(networkCells);
  const classroomCells = uniqueCells(rooms.flatMap((room) => room.cells ?? []));
  const classroomArea = classroomCells.length;
  const activityArea = uniqueCells(activityCells).length;

  const nearestDistances = [];
  const turnCounts = [];
  const detourCoefficients = [];
  const accessibleActivityAreas = [];

  for (const room of rooms) {
    const roomCells = room.cells ?? [];
    const nearestPath = shortestNetworkPathBetweenCellSets(roomCells, activityCells, networkCells);
    const straightDistance = distanceBetweenCellSets(roomCells, activityCells);
    const nearestDistance = nearestPath ? nearestPath.length - 1 : straightDistance;
    if (nearestDistance !== null) {
      nearestDistances.push(nearestDistance);
    }
    if (nearestPath) {
      turnCounts.push(countPathTurns(nearestPath));
      if (straightDistance && straightDistance > 0) {
        detourCoefficients.push((nearestPath.length - 1) / straightDistance);
      }
    }

    let accessibleArea = 0;
    for (const unit of activityUnits) {
      const unitCells = unit.cells ?? [];
      const path = shortestNetworkPathBetweenCellSets(roomCells, unitCells, networkCells);
      const distance = path ? path.length - 1 : distanceBetweenCellSets(roomCells, unitCells);
      if (distance !== null && distance <= ACCESSIBLE_ACTIVITY_DISTANCE_LIMIT) {
        accessibleArea += unitCells.length;
      }
    }
    accessibleActivityAreas.push(accessibleArea);
  }

  const connectedUnitIds = new Set();
  for (let indexA = 0; indexA < activityUnits.length; indexA += 1) {
    for (let indexB = indexA + 1; indexB < activityUnits.length; indexB += 1) {
      const unitA = activityUnits[indexA];
      const unitB = activityUnits[indexB];
      if (activityUnitTouches(unitA, unitB)) {
        connectedUnitIds.add(unitA.id ?? indexA);
        connectedUnitIds.add(unitB.id ?? indexB);
      }
    }
  }

  const accessibleActivityAreaAverage = average(accessibleActivityAreas);
  const { openBoundary, totalBoundary } = countOpenClassroomBoundary(rooms, new Set([...networkKeys, ...activityKeys]));
  return {
    roomCount: rooms.length,
    classroomArea,
    activityArea,
    averageNearestDistance: average(nearestDistances),
    nearestDistanceSum: nearestDistances.reduce((sum, distance) => sum + distance, 0),
    nearestDistanceCount: nearestDistances.length,
    perCapitaAccessibleActivityArea:
      accessibleActivityAreaAverage === null ? null : (accessibleActivityAreaAverage * CELL_AREA_M2) / DEFAULT_CLASS_SIZE,
    accessibleActivityAreaSum: accessibleActivityAreas.reduce((sum, area) => sum + area, 0),
    cumulativeOpportunityAccessibility:
      accessibleActivityAreaAverage === null ? null : accessibleActivityAreaAverage * CELL_AREA_M2,
    accessibleActivityAreaCount: accessibleActivityAreas.length,
    connectedUnitCount: connectedUnitIds.size,
    totalUnitCount: activityUnits.length,
    activityPlatformConnectivityRate: activityUnits.length ? connectedUnitIds.size / activityUnits.length : null,
    averageTurnCount: average(turnCounts),
    turnCountSum: turnCounts.reduce((sum, count) => sum + count, 0),
    turnCountSampleCount: turnCounts.length,
    detourCoefficient: average(detourCoefficients),
    detourCoefficientSum: detourCoefficients.reduce((sum, coefficient) => sum + coefficient, 0),
    detourCoefficientCount: detourCoefficients.length,
    openBoundary,
    totalBoundary,
    interfaceOpenness: totalBoundary ? openBoundary / totalBoundary : null,
    activitySpaceAreaRatio: classroomArea ? activityArea / classroomArea : null,
  };
}

function calculateActivitySchemeMetrics(classroomResult, activityResult, selectedPlanId = 1, walkwayResult = null) {
  let roomCount = 0;
  let classroomArea = 0;
  let activityArea = 0;
  let nearestDistanceSum = 0;
  let nearestDistanceCount = 0;
  let accessibleActivityAreaSum = 0;
  let accessibleActivityAreaCount = 0;
  let connectedUnitCount = 0;
  let totalUnitCount = 0;
  let turnCountSum = 0;
  let turnCountSampleCount = 0;
  let detourCoefficientSum = 0;
  let detourCoefficientCount = 0;
  let openBoundary = 0;
  let totalBoundary = 0;

  for (const activityFloor of activityResult?.floors ?? []) {
    const classroomFloor = classroomResult?.floors?.find((floor) => floor.floor_index === activityFloor.floor_index);
    const walkwayFloor = walkwayResult?.floors?.find((floor) => floor.floor_index === activityFloor.floor_index);
    const metrics = calculateActivityFloorMetrics(classroomFloor, activityFloor, selectedPlanId, walkwayFloor);

    roomCount += metrics.roomCount;
    classroomArea += metrics.classroomArea;
    activityArea += metrics.activityArea;
    nearestDistanceSum += metrics.nearestDistanceSum;
    nearestDistanceCount += metrics.nearestDistanceCount;
    accessibleActivityAreaSum += metrics.accessibleActivityAreaSum;
    accessibleActivityAreaCount += metrics.accessibleActivityAreaCount;
    connectedUnitCount += metrics.connectedUnitCount;
    totalUnitCount += metrics.totalUnitCount;
    turnCountSum += metrics.turnCountSum;
    turnCountSampleCount += metrics.turnCountSampleCount;
    detourCoefficientSum += metrics.detourCoefficientSum;
    detourCoefficientCount += metrics.detourCoefficientCount;
    openBoundary += metrics.openBoundary;
    totalBoundary += metrics.totalBoundary;
  }

  const cumulativeOpportunityAccessibility = accessibleActivityAreaCount
    ? accessibleActivityAreaSum / accessibleActivityAreaCount
    : null;
  const activityPlatformConnectivityRate = totalUnitCount ? connectedUnitCount / totalUnitCount : null;

  return {
    roomCount,
    classroomArea,
    activityArea,
    perCapitaAccessibleActivityArea:
      cumulativeOpportunityAccessibility === null
        ? null
        : (cumulativeOpportunityAccessibility * CELL_AREA_M2) / DEFAULT_CLASS_SIZE,
    activitySpaceAreaRatio: classroomArea ? activityArea / classroomArea : null,
    averageNearestDistance: nearestDistanceCount ? (nearestDistanceSum / nearestDistanceCount) * CELL_SIZE_M : null,
    cumulativeOpportunityAccessibility:
      cumulativeOpportunityAccessibility === null ? null : cumulativeOpportunityAccessibility * CELL_AREA_M2,
    connectedUnitCount,
    totalUnitCount,
    activityPlatformConnectivityRate,
    connectivityRate: activityPlatformConnectivityRate,
    detourCoefficient: detourCoefficientCount ? detourCoefficientSum / detourCoefficientCount : null,
    averageTurnCount: turnCountSampleCount ? turnCountSum / turnCountSampleCount : null,
    interfaceOpenness: totalBoundary ? openBoundary / totalBoundary : null,
    shadeCoverageRate: calculateActivityShadeCoverageRate(classroomResult, activityResult, selectedPlanId),
  };
}

const schemeMetricGroups = [
  {
    title: "I. 空间供给与容量",
    metrics: [
      { key: "perCapitaAccessibleActivityArea", label: "人均可达活动面积", format: "areaPerPersonM2" },
      { key: "activitySpaceAreaRatio", label: "活动空间面积比", format: "percent" },
    ],
  },
  {
    title: "II. 空间可达与机会",
    metrics: [
      { key: "averageNearestDistance", label: "平均可达距离", format: "meters1" },
      { key: "cumulativeOpportunityAccessibility", label: "累积机会可达性", format: "areaM2_1" },
    ],
  },
  {
    title: "III. 平台路径效率与连通",
    metrics: [
      { key: "activityPlatformConnectivityRate", label: "活动平台联通率", format: "percent" },
      { key: "detourCoefficient", label: "绕路系数", format: "ratio2" },
      { key: "averageTurnCount", label: "平均转折次数", format: "turns1" },
    ],
  },
  {
    title: "IV. 空间界面与环境支持",
    metrics: [
      { key: "interfaceOpenness", label: "界面开放度", format: "percent" },
      { key: "shadeCoverageRate", label: "活动空间遮阴覆盖率", format: "percent" },
    ],
  },
];

const schemeMetricScoringRules = [
  { key: "perCapitaAccessibleActivityArea", direction: "max", weight: 1 },
  { key: "activitySpaceAreaRatio", direction: "max", weight: 1 },
  { key: "averageNearestDistance", direction: "min", weight: 1 },
  { key: "cumulativeOpportunityAccessibility", direction: "max", weight: 1 },
  { key: "activityPlatformConnectivityRate", direction: "max", weight: 1 },
  { key: "detourCoefficient", direction: "min", weight: 1 },
  { key: "averageTurnCount", direction: "min", weight: 1 },
  { key: "interfaceOpenness", direction: "max", weight: 1 },
  { key: "shadeCoverageRate", direction: "max", weight: 1 },
];

function computeBatchSchemeScores(schemes) {
  if (!schemes?.length) {
    return { bySeed: {}, bestSeed: null };
  }

  const valueTable = schemeMetricScoringRules.map((rule) => {
    const values = schemes
      .map((scheme) => Number(scheme?.metrics?.[rule.key]))
      .filter((value) => Number.isFinite(value));
    return {
      ...rule,
      min: values.length ? Math.min(...values) : null,
      max: values.length ? Math.max(...values) : null,
    };
  });

  const bySeed = {};
  for (const scheme of schemes) {
    let weightedSum = 0;
    let weightSum = 0;

    for (const rule of valueTable) {
      const value = Number(scheme?.metrics?.[rule.key]);
      if (!Number.isFinite(value) || rule.min === null || rule.max === null) {
        continue;
      }

      let normalized = 1;
      if (rule.max !== rule.min) {
        normalized =
          rule.direction === "max"
            ? (value - rule.min) / (rule.max - rule.min)
            : (rule.max - value) / (rule.max - rule.min);
      }

      const weight = Number(rule.weight) || 0;
      weightedSum += normalized * weight;
      weightSum += weight;
    }

    bySeed[scheme.seed] = {
      score: weightSum > 0 ? (weightedSum / weightSum) * 100 : 0,
    };
  }

  const ranked = Object.entries(bySeed).sort((a, b) => b[1].score - a[1].score);
  return {
    bySeed,
    bestSeed: ranked.length ? Number(ranked[0][0]) : null,
  };
}

function getRadarMetricScore(metricValue, rule, minValue, maxValue) {
  const value = Number(metricValue);
  if (!Number.isFinite(value) || minValue === null || maxValue === null) {
    return 0;
  }
  if (maxValue === minValue) {
    return 1;
  }
  return rule.direction === "max"
    ? (value - minValue) / (maxValue - minValue)
    : (maxValue - value) / (maxValue - minValue);
}

function formatSchemeMetric(value, format) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "--";
  }

  switch (format) {
    case "percent":
      return `${Math.round(value * 100)}%`;
    case "cells1":
      return `${value.toFixed(1)} 格`;
    case "areaCells1":
      return `${value.toFixed(1)} 格`;
    case "areaPerPerson":
      return `${value.toFixed(2)} 格/人`;
    case "meters1":
      return `${value.toFixed(1)} m`;
    case "areaM2_1":
      return `${value.toFixed(1)} m²`;
    case "areaPerPersonM2":
      return `${value.toFixed(2)} m²/人`;
    case "turns1":
      return `${value.toFixed(1)} 次`;
    case "ratio2":
      return value.toFixed(2);
    default:
      return String(value);
  }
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

const matrixTypeLegend = {
  site: {
    code: "SITE",
    name: "场地底图表格",
    visualization: "grid_only",
    dimensions_m: [4, 4, 0],
  },
  stair: {
    code: "ST",
    name: "楼梯间",
    visualization: "block",
    dimensions_m: [4, 4, 4],
  },
  laboratory: {
    code: "LAB",
    name: "实验楼",
    visualization: "block",
    dimensions_m: [4, 4, 4],
  },
  playground: {
    code: "PG",
    name: "操场",
    visualization: "block",
    dimensions_m: [4, 4, 4],
  },
  classroom: {
    code: "CLS",
    name: "教室",
    visualization: "block",
    dimensions_m: [4, 4, 4],
  },
  walkway: {
    code: "WK",
    name: "走道",
    visualization: "flat_block",
    dimensions_m: [4, 4, 0.5],
  },
};

const matrixTypePriority = {
  site: 1,
  playground: 4,
  laboratory: 5,
  classroom: 6,
  walkway: 7,
  stair: 9,
};

function makeGridBounds(validCells) {
  if (!validCells?.length) {
    return null;
  }

  const xs = validCells.map((cell) => Number(cell[0])).filter(Number.isFinite);
  const ys = validCells.map((cell) => Number(cell[1])).filter(Number.isFinite);
  if (!xs.length || !ys.length) {
    return null;
  }

  const minI = Math.min(...xs);
  const maxI = Math.max(...xs);
  const minJ = Math.min(...ys);
  const maxJ = Math.max(...ys);
  return {
    min_i: minI,
    max_i: maxI,
    min_j: minJ,
    max_j: maxJ,
    columns: maxI - minI + 1,
    rows: maxJ - minJ + 1,
  };
}

function makeEmptyMatrix(rows, columns) {
  return Array.from({ length: rows }, () => Array.from({ length: columns }, () => ""));
}

function getMatrixPosition(bounds, cell) {
  const i = Number(cell?.[0]);
  const j = Number(cell?.[1]);
  if (!Number.isFinite(i) || !Number.isFinite(j)) {
    return null;
  }
  const row = bounds.max_j - j;
  const col = i - bounds.min_i;
  if (row < 0 || row >= bounds.rows || col < 0 || col >= bounds.columns) {
    return null;
  }
  return { i, j, row, col };
}

function rectangleCells(origin, width, height) {
  const cells = [];
  const i0 = Number(origin?.[0]);
  const j0 = Number(origin?.[1]);
  const w = Math.max(0, Math.floor(Number(width) || 0));
  const h = Math.max(0, Math.floor(Number(height) || 0));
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

function collectStairCells(stairsResult) {
  if (stairsResult?.all_stair_cells?.length) {
    return stairsResult.all_stair_cells;
  }

  const unit = stairsResult?.stair_unit ?? { width: 1, height: 1 };
  return (stairsResult?.all_stairs ?? []).flatMap((origin) => rectangleCells(origin, unit.width, unit.height));
}

function collectPlaygroundCells(selectedPlayground) {
  if (!selectedPlayground) {
    return [];
  }
  return rectangleCells(selectedPlayground.origin, selectedPlayground.w, selectedPlayground.h);
}

function collectClassroomCells(classroomResult, floorIndex, selectedPlanId) {
  const floor = classroomResult?.floors?.find((item) => item.floor_index === floorIndex);
  return getFloorRooms(floor, selectedPlanId).flatMap((room) => room.cells ?? []);
}

function collectWalkwayCells(walkwayResult, floorIndex) {
  const floor = walkwayResult?.floors?.find((item) => item.floor_index === floorIndex);
  return floor?.cells ?? [];
}

function createMatrixLayer({ id, label, kind, floorIndex = null, zBaseM = 0, bounds }) {
  return {
    id,
    label,
    kind,
    floor_index: floorIndex,
    z_base_m: zBaseM,
    matrix: makeEmptyMatrix(bounds.rows, bounds.columns),
    cells: [],
    _cellMap: new Map(),
  };
}

function addCellsToMatrixLayer(layer, bounds, type, cells, source) {
  const legend = matrixTypeLegend[type];
  if (!legend) {
    return;
  }

  const priority = matrixTypePriority[type] ?? 0;
  for (const rawCell of cells ?? []) {
    const position = getMatrixPosition(bounds, rawCell);
    if (!position) {
      continue;
    }

    const key = `${position.i},${position.j}`;
    const previous = layer._cellMap.get(key);
    if (previous && previous.priority > priority) {
      continue;
    }

    const item = {
      i: position.i,
      j: position.j,
      row: position.row,
      col: position.col,
      type,
      code: legend.code,
      name: legend.name,
      source,
      dimensions_m: legend.dimensions_m,
      priority,
    };
    layer._cellMap.set(key, item);
    layer.matrix[position.row][position.col] = legend.code;
  }
}

function finalizeMatrixLayer(layer) {
  const { _cellMap, ...serializableLayer } = layer;
  serializableLayer.cells = Array.from(_cellMap.values()).sort((a, b) => a.row - b.row || a.col - b.col);
  return serializableLayer;
}

function buildSchemeFloorMatrices({ bounds, validCells, stairCells, playgroundCells, classroomResult, walkwayResult, selectedPlanId, floorSpacingM }) {
  return [0, 1, 2, 3].map((floorIndex) => {
    const layer = createMatrixLayer({
      id: `floor_${floorIndex + 1}`,
      label: `${floorIndex + 1}F`,
      kind: "floor",
      floorIndex,
      zBaseM: floorIndex * floorSpacingM,
      bounds,
    });

    if (floorIndex === 0) {
      addCellsToMatrixLayer(layer, bounds, "site", validCells, "site.valid_cells");
    }

    if (floorIndex <= 2) {
      addCellsToMatrixLayer(layer, bounds, "playground", playgroundCells, "selected_playground");
    }

    if (floorIndex >= 1) {
      addCellsToMatrixLayer(
        layer,
        bounds,
        "classroom",
        collectClassroomCells(classroomResult, floorIndex, selectedPlanId),
        `classroom_result.floors.${floorIndex}`,
      );
      addCellsToMatrixLayer(
        layer,
        bounds,
        "walkway",
        collectWalkwayCells(walkwayResult, floorIndex),
        `walkway_result.floors.${floorIndex}`,
      );
    }

    addCellsToMatrixLayer(layer, bounds, "stair", stairCells, "stairs_result.all_stair_cells");
    return finalizeMatrixLayer(layer);
  });
}

function buildRhinoMatrixExport({
  siteResult,
  cell,
  selectedPlayground,
  stairsResult,
  classroomResult,
  walkwayResult,
  selectedClassroomPlanId,
  schemeSeed,
  schemeBatch = null,
}) {
  const bounds = makeGridBounds(siteResult?.valid_cells ?? []);
  if (!bounds) {
    throw new Error("缺少场地有效网格，无法导出矩阵。");
  }

  const validCells = siteResult?.valid_cells ?? [];
  const stairCells = collectStairCells(stairsResult);
  const playgroundCells = collectPlaygroundCells(selectedPlayground);
  const floorSpacingM = 4;
  const schemeSpacingM = Math.max(1, bounds.columns + 4) * 4;
  const baseMatrix = createMatrixLayer({
    id: "site_base",
    label: "场地底图表格",
    kind: "site_base",
    zBaseM: 0,
    bounds,
  });
  addCellsToMatrixLayer(baseMatrix, bounds, "site", validCells, "site.valid_cells");

  const exportSchemes = schemeBatch?.length
    ? schemeBatch
    : [
        {
          seed: schemeSeed,
          classroom_result: classroomResult,
          walkway_result: walkwayResult,
          selected_classroom_plan_id: selectedClassroomPlanId,
        },
      ];
  const schemes = exportSchemes.map((scheme, index) => {
    const floorMatrices = buildSchemeFloorMatrices({
      bounds,
      validCells,
      stairCells,
      playgroundCells,
      classroomResult: scheme.classroom_result,
      walkwayResult: scheme.walkway_result,
      selectedPlanId: scheme.selected_classroom_plan_id ?? selectedClassroomPlanId,
      floorSpacingM,
    }).map((layer) => ({
      ...layer,
      id: `scheme_${scheme.seed}_${layer.id}`,
      scheme_seed: scheme.seed,
      scheme_index: index,
    }));
    return {
      seed: scheme.seed,
      scheme_index: index,
      label: `种子 ${scheme.seed}`,
      offset_m: [index * schemeSpacingM, 0, 0],
      selected_classroom_plan_id: scheme.selected_classroom_plan_id ?? selectedClassroomPlanId,
      floor_matrices: floorMatrices,
      matrices: floorMatrices,
    };
  });
  const floorMatrices = schemes[0]?.floor_matrices ?? [];

  const base = finalizeMatrixLayer(baseMatrix);
  return {
    version: "1.0.0",
    exported_at: new Date().toISOString(),
    source: "结果总览方案结果",
    seed: schemeSeed,
    selected_classroom_plan_id: selectedClassroomPlanId,
    grid: {
      bounds,
      rows_are_top_to_bottom: true,
      empty_code: "",
      valid_cell_count: validCells.length,
    },
    visualization: {
      cell_size_m: 4,
      source_cell_size: cell,
      source_cell_size_unit: "millimeter",
      vertical_spacing_m: floorSpacingM,
      scheme_spacing_m: schemeSpacingM,
      schemes_are_horizontal: true,
      block_size_m: [4, 4, 4],
      flat_block_size_m: [4, 4, 0.5],
      site_base_is_grid_only: true,
      floors_are_aligned_by_original_grid_indices: true,
    },
    legend: matrixTypeLegend,
    base_matrix: base,
    floor_matrices: floorMatrices,
    schemes,
    matrices: [base, ...floorMatrices],
  };
}

function downloadJsonFile(filename, payload) {
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function requestJson(url, options = {}) {
  const { timeout = 120000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeout);

  let response;
  try {
    response = await fetch(url, { ...fetchOptions, signal: controller.signal });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error("请求超时，请检查后端服务或调整生成参数后重试");
    }
    throw error;
  } finally {
    window.clearTimeout(timeoutId);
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
  const [cell, setCell] = useState(4000);
  const [edgeWeights, setEdgeWeights] = useState(defaultEdgeWeights);

  const [siteResult, setSiteResult] = useState(null);
  const [playgroundParams, setPlaygroundParams] = useState(defaultPlaygroundParams);
  const [playgroundCandidates, setPlaygroundCandidates] = useState([]);
  const [playgroundCount, setPlaygroundCount] = useState(0);
  const [recommendedPlaygroundId, setRecommendedPlaygroundId] = useState(null);
  const [selectedPlaygroundId, setSelectedPlaygroundId] = useState(null);

  const [stairsParams, setStairsParams] = useState(defaultStairsParams);
  const [stairsResult, setStairsResult] = useState(null);

  const [classroomParams, setClassroomParams] = useState(defaultClassroomParams);
  const [classroomResult, setClassroomResult] = useState(null);
  const [groundFloorParams, setGroundFloorParams] = useState(defaultGroundFloorParams);
  const [groundFloorResult, setGroundFloorResult] = useState(null);
  const [activityResult, setActivityResult] = useState(null);
  const [walkwayResult, setWalkwayResult] = useState(null);
  const [visibleLayerKeys, setVisibleLayerKeys] = useState([]);
  const [activeFloorIndex, setActiveFloorIndex] = useState(1);
  const [canvasZoom, setCanvasZoom] = useState(1);
  const [selectedClassroomPlanId, setSelectedClassroomPlanId] = useState(1);
  const [schemeSeed, setSchemeSeed] = useState(defaultSchemeSeed);
  const [schemeSeedStart, setSchemeSeedStart] = useState(defaultSchemeSeed);
  const [schemeBatch, setSchemeBatch] = useState([]);
  const [selectedSchemeSeed, setSelectedSchemeSeed] = useState(defaultSchemeSeed);
  const [selectedRadarSeed, setSelectedRadarSeed] = useState(defaultSchemeSeed);
  const [compareRadarEnabled, setCompareRadarEnabled] = useState(false);
  const [compareRadarSeed, setCompareRadarSeed] = useState(defaultSchemeSeed);

  const [parsing, setParsing] = useState(false);
  const [generatingPlaygrounds, setGeneratingPlaygrounds] = useState(false);
  const [generatingStairs, setGeneratingStairs] = useState(false);
  const [generatingClassrooms, setGeneratingClassrooms] = useState(false);
  const [generatingGroundFloor, setGeneratingGroundFloor] = useState(false);
  const [generatingActivitySpaces, setGeneratingActivitySpaces] = useState(false);
  const [generatingWalkways, setGeneratingWalkways] = useState(false);
  const [generatingSeedScheme, setGeneratingSeedScheme] = useState(false);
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
    const options = stairsResult?.corridors?.cells?.length ? [{ label: "走廊", value: "corridors" }] : [];
    if (groundFloorResult?.spaces?.length) {
      options.push({ label: "1F 功能空间", value: "ground" });
    }
    for (const floor of classroomResult?.floors ?? []) {
      if (floor.generated) {
        options.push({ label: floor.label, value: `classroom-${floor.floor_index}` });
      }
    }
    for (const floor of activityResult?.floors ?? []) {
      if (floor.generated) {
        options.push({ label: floor.label, value: `activity-${floor.floor_index}` });
      }
    }
    for (const floor of walkwayResult?.floors ?? []) {
      if (floor.generated) {
        options.push({ label: floor.label, value: `walkway-${floor.floor_index}` });
      }
    }
    return options;
  }, [activityResult, classroomResult, groundFloorResult, stairsResult, walkwayResult]);

  const activitySchemeMetrics = useMemo(
    () => calculateActivitySchemeMetrics(classroomResult, activityResult, selectedClassroomPlanId, walkwayResult),
    [activityResult, classroomResult, selectedClassroomPlanId, walkwayResult],
  );
  const selectedBatchScheme = useMemo(
    () => schemeBatch.find((scheme) => scheme.seed === selectedSchemeSeed) || null,
    [schemeBatch, selectedSchemeSeed],
  );
  const batchScoring = useMemo(() => computeBatchSchemeScores(schemeBatch), [schemeBatch]);
  const radarMetricRange = useMemo(() => {
    return schemeMetricScoringRules.map((rule) => {
      const values = schemeBatch
        .map((scheme) => Number(scheme?.metrics?.[rule.key]))
        .filter((value) => Number.isFinite(value));
      return {
        ...rule,
        min: values.length ? Math.min(...values) : null,
        max: values.length ? Math.max(...values) : null,
      };
    });
  }, [schemeBatch]);
  const selectedRadarScheme = useMemo(
    () => schemeBatch.find((scheme) => scheme.seed === selectedRadarSeed) || schemeBatch[0] || null,
    [schemeBatch, selectedRadarSeed],
  );
  const selectedCompareRadarScheme = useMemo(
    () => schemeBatch.find((scheme) => scheme.seed === compareRadarSeed) || null,
    [schemeBatch, compareRadarSeed],
  );

  const summaryItems = [
    {
      title: "场地解析",
      status: siteResult ? "finish" : "process",
      content: siteResult ? `已解析 ${siteResult.valid_cells?.length ?? 0} 个有效网格` : "上传 DXF 并生成边界与有效网格",
    },
    {
      title: "操场候选",
      status: playgroundCount > 0 ? "finish" : siteResult ? "process" : "wait",
      content: playgroundCount > 0 ? `已生成 ${playgroundCount} 个候选，含推荐方案` : "生成操场候选并计算噪音权重推荐",
    },
    {
      title: "楼梯与走廊",
      status: stairsResult ? "finish" : selectedPlayground ? "process" : "wait",
      content: stairsResult
        ? `楼梯 ${stairsResult.all_stairs?.length ?? 0} 个，走廊 ${stairsResult.corridors?.count ?? 0} 格`
        : "在扣除操场后的剩余区域生成楼梯走廊",
    },
    {
      title: "多层教室",
      status: classroomResult ? "finish" : stairsResult ? "process" : "wait",
      content: classroomResult
        ? `已生成 ${classroomResult.floors?.reduce((sum, item) => sum + (item.count || 0), 0) ?? 0} 个教室`
        : "基于走廊与跨层约束逐层生成教室",
    },
    {
      title: "活动空间",
      status: walkwayResult ? "finish" : activityResult ? "process" : classroomResult ? "process" : "wait",
      content: activityResult
        ? `活动空间 ${activityResult.floors?.reduce((sum, item) => sum + (item.count || 0), 0) ?? 0} 格，走道 ${walkwayResult?.count ?? 0} 格`
        : "由相邻楼层教室未重叠部分生成",
    },
  ];

  const drawLayoutCanvas = (canvas, options = {}) => {
    if (!canvas) {
      return;
    }

    const {
      classroomPlan = null,
      selectedPlanId = selectedClassroomPlanId,
      showConfiguredLayers = true,
    } = options;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);

    if (!siteResult) {
      return;
    }

    const projection = buildProjection(siteResult.bounds);
    const weightItems = siteResult.cell_weights?.cells ?? [];
    const weightMin = siteResult.cell_weights?.min ?? 0;
    const weightMax = siteResult.cell_weights?.max ?? 0;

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

    if (visibleLayerKeys.includes("corridors")) {
      for (const corridorCell of stairsResult?.corridors?.cells ?? []) {
        const rect = projection.rect(corridorCell[0] * cell, corridorCell[1] * cell, cell, cell);
        ctx.save();
        ctx.fillStyle = "rgba(37, 99, 235, 0.72)";
        ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
        ctx.restore();
      }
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

    const drawClassroomFloor = (floor) => {
      const rooms = getFloorRooms(floor, selectedPlanId);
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

    const drawActivityFloor = (floor) => {
      const paletteIndex = Math.max(0, floor.floor_index - 2) % activityPalette.length;
      floor.cells?.forEach(([i, j]) => {
        const rect = projection.rect(i * cell, j * cell, cell, cell);
        ctx.save();
        ctx.fillStyle = activityPalette[paletteIndex];
        ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
        ctx.strokeStyle = activityStroke[paletteIndex];
        ctx.lineWidth = 1.4;
        ctx.setLineDash([4, 3]);
        ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
        ctx.restore();
      });
    };

    const drawWalkwayFloor = (floor) => {
      const paletteIndex = Math.max(0, floor.floor_index - 2) % walkwayPalette.length;
      floor.cells?.forEach(([i, j]) => {
        const rect = projection.rect(i * cell, j * cell, cell, cell);
        ctx.save();
        ctx.fillStyle = walkwayPalette[paletteIndex];
        ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
        ctx.strokeStyle = walkwayStroke[paletteIndex];
        ctx.lineWidth = 1.6;
        ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
        ctx.restore();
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
      for (const floor of activityResult?.floors ?? []) {
        if (visibleLayerKeys.includes(`activity-${floor.floor_index}`)) {
          drawActivityFloor(floor);
        }
      }
      for (const floor of walkwayResult?.floors ?? []) {
        if (visibleLayerKeys.includes(`walkway-${floor.floor_index}`)) {
          drawWalkwayFloor(floor);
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
      const stairUnit = stairsResult?.stair_unit ?? { width: 2, height: 2 };
      (cells ?? []).forEach((stairCell, index) => {
        const rect = projection.rect(
          stairCell[0] * cell,
          stairCell[1] * cell,
          stairUnit.width * cell,
          stairUnit.height * cell
        );
        const centerX = rect.x + rect.w / 2;
        const centerY = rect.y + rect.h / 2;

        ctx.save();
        ctx.fillStyle = fillColor;
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = 2;
        ctx.fillRect(rect.x, rect.y, rect.w, rect.h);
        ctx.strokeRect(rect.x, rect.y, rect.w, rect.h);
        ctx.restore();

        drawLabel(ctx, centerX, centerY - 18, `${prefix}${index + 1}`, strokeColor);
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
    activityResult,
    walkwayResult,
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
    setStairsResult(null);
    setVisibleLayerKeys((prev) => prev.filter((item) => item !== "corridors"));
    resetGroundFloorStage();
  };

  const resetClassroomStage = () => {
    setClassroomResult(null);
    setSchemeBatch([]);
    resetActivityStage();
    setActiveFloorIndex(1);
  };

  const resetGroundFloorStage = () => {
    setGroundFloorResult(null);
    setVisibleLayerKeys((prev) => prev.filter((key) => key !== "ground"));
  };

  const resetActivityStage = () => {
    setActivityResult(null);
    resetWalkwayStage();
    setVisibleLayerKeys((prev) => prev.filter((key) => !key.startsWith("activity-")));
  };

  const resetWalkwayStage = () => {
    setWalkwayResult(null);
    setVisibleLayerKeys((prev) => prev.filter((key) => !key.startsWith("walkway-")));
  };

  const buildActivityResultForClassrooms = (nextClassroomResult, selectedPlanId = 1, seed = schemeSeed) => {
    const floors = buildActivitySpaces(nextClassroomResult, selectedPlanId);
    return {
      mode: "classroom_overlap_activity_space_generator",
      seed,
      floors,
      count: floors.reduce((sum, floor) => sum + floor.count, 0),
    };
  };

  const requestClassroomScheme = async (seed) => {
    return requestJson(`${API_BASE}/api/classrooms`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        site: siteResult,
        stairs_result: stairsResult,
        floor_generation: {
          classroom: {
            ...classroomParams,
            seed,
          },
          constraint_hooks: {
            reserved: classroomParams.reserved || {},
          },
        },
      }),
    });
  };

  const requestWalkwayScheme = async (nextClassroomResult, nextActivityResult) => {
    return requestJson(`${API_BASE}/api/walkways`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        site: siteResult,
        stairs_result: stairsResult,
        classroom_result: nextClassroomResult,
        activity_result: nextActivityResult,
      }),
    });
  };

  const handleParseSite = async () => {
    const formData = new FormData();
    if (file) {
      formData.append("dxf", file);
    }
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
      message.success("场地解析完成");
    } catch (error) {
      setSiteResult(null);
      resetPlaygroundStage();
      resetStairsStage();
      resetClassroomStage();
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
          playground: toBackendPlaygroundParams(playgroundParams),
        }),
      });

      setPlaygroundCandidates(data.candidates ?? []);
      setPlaygroundCount(data.count ?? 0);
      setRecommendedPlaygroundId(data.recommended_id ?? null);
      setSelectedPlaygroundId(data.recommended_id ?? data.candidates?.[0]?.id ?? null);
      resetStairsStage();
      resetClassroomStage();
      message.success(`已生成 ${data.count ?? 0} 个操场候选，并标出推荐方案`);
    } catch (error) {
      resetPlaygroundStage();
      resetStairsStage();
      resetClassroomStage();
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

      setStairsResult(data);
      setVisibleLayerKeys((prev) => Array.from(new Set([...prev, "corridors"])));
      resetClassroomStage();
      message.success("楼梯与走廊方案生成完成");
    } catch (error) {
      resetStairsStage();
      resetClassroomStage();
      message.error(error.message || "楼梯与走廊方案生成失败");
    } finally {
      setGeneratingStairs(false);
    }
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
      resetGroundFloorStage();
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
      const seed = toPositiveInteger(schemeSeed, defaultSchemeSeed);
      const data = await requestClassroomScheme(seed);

      setClassroomResult(data);
      setSchemeBatch([]);
      setSelectedSchemeSeed(seed);
      resetActivityStage();
      const firstGeneratedFloor = data.floors?.find((floor) => floor.generated)?.floor_index ?? 0;
      setActiveFloorIndex(firstGeneratedFloor);
      setSelectedClassroomPlanId(1);
      message.success("多层教室生成完成");
    } catch (error) {
      setClassroomResult(null);
      resetActivityStage();
      message.error(error.message || "教室生成失败");
    } finally {
      setGeneratingClassrooms(false);
    }
  };

  const handleGenerateActivitySpaces = () => {
    if (!classroomResult?.floors?.length) {
      message.warning("请先生成多层教室");
      return;
    }

    setGeneratingActivitySpaces(true);
    try {
      const result = buildActivityResultForClassrooms(
        classroomResult,
        selectedClassroomPlanId,
        classroomResult?.generation?.classroom?.seed ?? schemeSeed,
      );
      setActivityResult(result);
      setSchemeBatch([]);
      resetWalkwayStage();
      const nextVisible = result.floors.filter((floor) => floor.generated).map((floor) => `activity-${floor.floor_index}`);
      setVisibleLayerKeys((prev) => Array.from(new Set([...prev, ...nextVisible])));
      message.success(`活动空间生成完成：${result.count} 格`);
    } finally {
      setGeneratingActivitySpaces(false);
    }
  };

  const handleGenerateWalkways = async () => {
    if (!siteResult || !stairsResult || !classroomResult?.floors?.length) {
      message.warning("请先完成楼梯与多层教室生成");
      return;
    }

    if (!activityResult?.floors?.length) {
      message.warning("请先生成活动空间");
      return;
    }

    setGeneratingWalkways(true);
    try {
      const data = await requestWalkwayScheme(classroomResult, activityResult);

      setWalkwayResult(data);
      setSchemeBatch([]);
      const nextVisible = data.floors?.filter((floor) => floor.generated).map((floor) => `walkway-${floor.floor_index}`) ?? [];
      setVisibleLayerKeys((prev) => Array.from(new Set([...prev, ...nextVisible])));
      message.success(`走道生成完成：${data.count ?? 0} 格`);
    } catch (error) {
      resetWalkwayStage();
      message.error(error.message || "走道生成失败");
    } finally {
      setGeneratingWalkways(false);
    }
  };

  const handleApplySchemeSeed = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    if (!stairsResult) {
      message.warning("请先生成楼梯与走廊");
      return;
    }

    const seed = toPositiveInteger(schemeSeed, defaultSchemeSeed);
    setGeneratingSeedScheme(true);
    setGeneratingClassrooms(true);
    setGeneratingActivitySpaces(true);
    setGeneratingWalkways(true);
    try {
      const nextClassroomResult = await requestClassroomScheme(seed);
      const nextActivityResult = buildActivityResultForClassrooms(nextClassroomResult, 1, seed);
      const nextWalkwayResult = await requestWalkwayScheme(nextClassroomResult, nextActivityResult);
      const firstGeneratedFloor = nextClassroomResult.floors?.find((floor) => floor.generated)?.floor_index ?? 0;
      const nextActivityVisible =
        nextActivityResult.floors?.filter((floor) => floor.generated).map((floor) => `activity-${floor.floor_index}`) ?? [];
      const nextWalkwayVisible =
        nextWalkwayResult.floors?.filter((floor) => floor.generated).map((floor) => `walkway-${floor.floor_index}`) ?? [];

      setClassroomResult(nextClassroomResult);
      setActivityResult(nextActivityResult);
      setWalkwayResult(nextWalkwayResult);
      setActiveFloorIndex(firstGeneratedFloor);
      setSelectedClassroomPlanId(1);
      setVisibleLayerKeys((prev) => {
        const base = prev.filter((key) => !key.startsWith("activity-") && !key.startsWith("walkway-"));
        return Array.from(new Set([...base, ...nextActivityVisible, ...nextWalkwayVisible]));
      });
      message.success(`种子 ${seed} 的教室、活动空间与走道方案已生成`);
    } catch (error) {
      setClassroomResult(null);
      resetActivityStage();
      message.error(error.message || "种子方案生成失败");
    } finally {
      setGeneratingSeedScheme(false);
      setGeneratingClassrooms(false);
      setGeneratingActivitySpaces(false);
      setGeneratingWalkways(false);
    }
  };

  const handleGenerateSchemeBatch = async () => {
    if (!siteResult) {
      message.warning("请先完成场地解析");
      return;
    }

    if (!stairsResult) {
      message.warning("请先生成楼梯与走廊");
      return;
    }

    const startSeed = toPositiveInteger(schemeSeedStart, defaultSchemeSeed);
    const seeds = Array.from({ length: SCHEME_BATCH_SIZE }, (_, index) => startSeed + index);
    setGeneratingSeedScheme(true);
    setGeneratingClassrooms(true);
    setGeneratingActivitySpaces(true);
    setGeneratingWalkways(true);
    try {
      const nextSchemes = [];
      for (const seed of seeds) {
        const nextClassroomResult = await requestClassroomScheme(seed);
        const nextActivityResult = buildActivityResultForClassrooms(nextClassroomResult, 1, seed);
        const nextWalkwayResult = await requestWalkwayScheme(nextClassroomResult, nextActivityResult);
        nextSchemes.push({
          seed,
          selected_classroom_plan_id: 1,
          classroom_result: nextClassroomResult,
          activity_result: nextActivityResult,
          walkway_result: nextWalkwayResult,
          metrics: calculateActivitySchemeMetrics(nextClassroomResult, nextActivityResult, 1, nextWalkwayResult),
        });
      }

      const firstScheme = nextSchemes[0];
      const nextBatchScoring = computeBatchSchemeScores(nextSchemes);
      const firstGeneratedFloor = firstScheme.classroom_result.floors?.find((floor) => floor.generated)?.floor_index ?? 0;
      const nextActivityVisible =
        firstScheme.activity_result.floors?.filter((floor) => floor.generated).map((floor) => `activity-${floor.floor_index}`) ?? [];
      const nextWalkwayVisible =
        firstScheme.walkway_result.floors?.filter((floor) => floor.generated).map((floor) => `walkway-${floor.floor_index}`) ?? [];

      setSchemeBatch(nextSchemes);
      setSelectedSchemeSeed(firstScheme.seed);
      setSelectedRadarSeed(firstScheme.seed);
      setCompareRadarSeed(nextBatchScoring.bestSeed ?? firstScheme.seed);
      setSchemeSeed(firstScheme.seed);
      setClassroomResult(firstScheme.classroom_result);
      setActivityResult(firstScheme.activity_result);
      setWalkwayResult(firstScheme.walkway_result);
      setActiveFloorIndex(firstGeneratedFloor);
      setSelectedClassroomPlanId(1);
      setVisibleLayerKeys((prev) => {
        const base = prev.filter((key) => !key.startsWith("activity-") && !key.startsWith("walkway-"));
        return Array.from(new Set([...base, ...nextActivityVisible, ...nextWalkwayVisible]));
      });
      message.success(`已生成种子 ${startSeed} 至 ${startSeed + SCHEME_BATCH_SIZE - 1} 的 10 个方案`);
    } catch (error) {
      setSchemeBatch([]);
      resetActivityStage();
      message.error(error.message || "批量方案生成失败");
    } finally {
      setGeneratingSeedScheme(false);
      setGeneratingClassrooms(false);
      setGeneratingActivitySpaces(false);
      setGeneratingWalkways(false);
    }
  };

  const handleSelectScheme = (scheme) => {
    if (!scheme) {
      return;
    }
    const firstGeneratedFloor = scheme.classroom_result?.floors?.find((floor) => floor.generated)?.floor_index ?? 0;
    const nextActivityVisible =
      scheme.activity_result?.floors?.filter((floor) => floor.generated).map((floor) => `activity-${floor.floor_index}`) ?? [];
    const nextWalkwayVisible =
      scheme.walkway_result?.floors?.filter((floor) => floor.generated).map((floor) => `walkway-${floor.floor_index}`) ?? [];

    setSelectedSchemeSeed(scheme.seed);
    setSelectedRadarSeed(scheme.seed);
    setSchemeSeed(scheme.seed);
    setClassroomResult(scheme.classroom_result);
    setActivityResult(scheme.activity_result);
    setWalkwayResult(scheme.walkway_result);
    setSelectedClassroomPlanId(scheme.selected_classroom_plan_id ?? 1);
    setActiveFloorIndex(firstGeneratedFloor);
    setVisibleLayerKeys((prev) => {
      const base = prev.filter((key) => !key.startsWith("activity-") && !key.startsWith("walkway-"));
      return Array.from(new Set([...base, ...nextActivityVisible, ...nextWalkwayVisible]));
    });
  };

  const handleExportRhinoModel = async () => {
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
    if (!classroomResult?.floors?.length && !schemeBatch.length) {
      message.warning("请先生成多层教室");
      return;
    }
    if (!walkwayResult?.floors?.length && !schemeBatch.length) {
      message.warning("请先生成走道");
      return;
    }

    const exportScheme =
      selectedBatchScheme ?? {
        seed: classroomResult?.generation?.classroom?.seed ?? schemeSeed,
        selected_classroom_plan_id: selectedClassroomPlanId,
        classroom_result: classroomResult,
        activity_result: activityResult,
        walkway_result: walkwayResult,
      };

    setExportingRhino(true);
    try {
      const data = await requestJson(`${API_BASE}/api/export-rhino`, {
        method: "POST",
        timeout: 600000,
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          site: siteResult,
          cell_size: cell,
          selected_playground: selectedPlayground
            ? { origin: selectedPlayground.origin, w: selectedPlayground.w, h: selectedPlayground.h, name: "Playground" }
            : null,
          stairs_result: stairsResult,
          classroom_result: exportScheme.classroom_result,
          activity_result: exportScheme.activity_result,
          walkway_result: exportScheme.walkway_result,
          selected_classroom_plan_id: exportScheme.selected_classroom_plan_id ?? selectedClassroomPlanId,
          scheme_seed: exportScheme.seed,
          floor_heights: [4000, 4000, 4000, 4000],
          playground_extrude_height: 300,
        }),
      });

      window.open(`${API_BASE}${data.download_url}`, "_blank", "noopener,noreferrer");
      message.success(`已生成当前选择方案的 Rhino 3DM 模型（种子 ${exportScheme.seed ?? "当前"}）`);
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
      title: "噪声权重范围",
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
          <Tag color="blue">活动空间</Tag>
        </Space>
      </header>

      <main className="page-content">
        <section className="hero-section">
          <Space orientation="vertical" size={18} style={{ width: "100%" }}>
            <Tag className="hero-kicker" variant="filled">
              多阶段交互流程
            </Tag>
            <Title className="hero-title" level={1}>
              建筑平面设计智能体（v3.0）
            </Title>
            <Paragraph className="hero-copy">
              从四向边界噪声权重推荐操场位置，再到楼梯、走廊、多层教室与活动空间生成，一次打通整条空间布局流程。本版本新增 Rhino 模型导出与多方案雷达对比。
            </Paragraph>

            <Row gutter={[16, 16]}>
              <Col xs={24} md={8}>
                <Card className="hero-card" variant="borderless">
                  <div className="hero-card-header">
                    <div>
                      <Text type="secondary">当前状态</Text>
                      <Title level={4}>五阶段工作流</Title>
                    </div>
                    <div className="hero-card-icon">
                      <RadarChartOutlined />
                    </div>
                  </div>
                  <Steps orientation="vertical" size="small" items={summaryItems} style={{ marginTop: 18 }} />
                </Card>
              </Col>

              <Col xs={24} md={16}>
                <Card className="hero-card" variant="borderless">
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
                      逐层教室生成并预留约束扩展口
                  </Tag>
                  </Space>
                </Card>
              </Col>
            </Row>
          </Space>
        </section>

        <section className="workspace-section">
          <Row gutter={[24, 24]} align="top">
            <Col xs={24} xl={9} className="workspace-aside">
              <Card
                className="panel-card"
                title="1. 场地解析"
                extra={<Tag color={siteResult ? "success" : "default"}>{siteResult ? "已完成" : "待解析"}</Tag>}
              >
                <Space orientation="vertical" size={18} style={{ width: "100%" }}>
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
                    <p className="ant-upload-hint">未选择文件时默认使用项目根目录 dt.dxf</p>
                  </Dragger>

                  <div className="field-block">
                    <Text strong>CELL 尺寸</Text>
                    <InputNumber
                      className="full-width"
                      min={1}
                      step={100}
                      value={cell}
                      onChange={(value) => setCell(toNumber(value, 4000))}
                    />
                  </div>

                  <Row gutter={[12, 12]}>
                    {[
                      ["top", "北侧噪声权重（dB）"],
                      ["right", "东侧噪声权重（dB）"],
                      ["bottom", "南侧噪声权重（dB）"],
                      ["left", "西侧噪声权重（dB）"],
                    ].map(([key, label]) => (
                      <Col xs={24} sm={12} key={key}>
                        <div className="field-block">
                          <Text strong>{label}</Text>
                          <InputNumber
                            className="full-width"
                            min={0}
                            max={120}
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
                <Space orientation="vertical" size={18} style={{ width: "100%" }}>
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
                      {playgroundCandidates.map((item) => {
                          const selected = item.id === selectedPlaygroundId;
                          const recommended = item.id === recommendedPlaygroundId;
                          return (
                            <div
                              key={item.id}
                              role="button"
                              tabIndex={0}
                              className={`candidate-item ${selected ? "candidate-item-selected" : ""}`}
                              onClick={() => {
                                setSelectedPlaygroundId(item.id);
                                resetStairsStage();
                                resetClassroomStage();
                              }}
                              onKeyDown={(event) => {
                                if (event.key === "Enter" || event.key === " ") {
                                  event.preventDefault();
                                  setSelectedPlaygroundId(item.id);
                                  resetStairsStage();
                                  resetClassroomStage();
                                }
                              }}
                              style={{ cursor: "pointer" }}
                            >
                              <Space orientation="vertical" size={6} style={{ width: "100%" }}>
                                <Space wrap>
                                  <Tag color={selected ? "success" : "default"}>方案 {item.id}</Tag>
                                  {recommended ? <Tag color="gold">推荐</Tag> : null}
                                  {item.attached_edge ? <Tag color="processing">贴边</Tag> : <Tag>非贴边</Tag>}
                                </Space>
                                <Text strong>
                                  origin = ({item.origin[0]}, {item.origin[1]})
                                </Text>
                                <Text type="secondary">
                                  尺寸 = {getDisplayPlaygroundSize(item).width} × {getDisplayPlaygroundSize(item).height}，覆盖 {item.cells?.length ?? 0} 个网格
                                </Text>
                                <Text type="secondary">噪音权重总和 = {item.noise_score ?? 0}</Text>
                              </Space>
                            </div>
                          );
                        })}
                    </div>
                  )}
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="3. 楼梯与走廊"
                extra={<Tag color={stairsResult ? "volcano" : "default"}>{stairsResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space orientation="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>新增楼梯组数</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={stairsParams.count}
                          onChange={(value) => setStairsParams((prev) => ({ ...prev, count: toNumber(value, prev.count) }))}
                        />
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>组间竖向间距</Text>
                        <Space.Compact className="full-width">
                          <InputNumber
                            className="full-width"
                            min={1}
                            value={stairsParams.group_vertical_gap_m}
                            onChange={(value) =>
                              setStairsParams((prev) => {
                                const next = toNumber(value, prev.group_vertical_gap_m ?? 35);
                                return { ...prev, group_vertical_gap_m: next, min_dist_cells: next };
                              })
                            }
                          />
                          <Button disabled>米</Button>
                        </Space.Compact>
                      </div>
                    </Col>
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>组内横向间距</Text>
                        <Space.Compact className="full-width">
                          <InputNumber
                            className="full-width"
                            min={1}
                            value={stairsParams.group_horizontal_gap_m}
                            onChange={(value) =>
                              setStairsParams((prev) => {
                                const next = toNumber(value, prev.group_horizontal_gap_m ?? 40);
                                return { ...prev, group_horizontal_gap_m: next, max_neighbor_dist: next };
                              })
                            }
                          />
                          <Button disabled>米</Button>
                        </Space.Compact>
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
                    <Col xs={24} sm={12}>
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
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>楼梯方案种子</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={stairsParams.seed}
                          onChange={(value) => setStairsParams((prev) => ({ ...prev, seed: toPositiveInteger(value, prev.seed ?? 1) }))}
                        />
                      </div>
                    </Col>
                  </Row>

                  <Space wrap>
                    {selectedPlayground ? (
                      <Tag color="success">
                        当前操场：origin ({selectedPlayground.origin[0]}, {selectedPlayground.origin[1]})，尺寸 {getDisplayPlaygroundSize(selectedPlayground).width} × {getDisplayPlaygroundSize(selectedPlayground).height}
                      </Tag>
                    ) : (
                      <Tag>请先选中一个操场方案</Tag>
                    )}
                    <Tag color="blue">生成区域：场地内扣除操场后的剩余区域</Tag>
                  </Space>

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

                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="楼梯组" value={stairsResult?.stair_groups?.length ?? 0} />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="楼梯种子" value={stairsResult?.debug?.seed ?? stairsParams.seed ?? "-"} />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="楼梯总数" value={stairsResult?.stairs?.length ?? 0} />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="组内横向间距" value={stairsResult?.debug?.horizontal_gap_m ?? 40} suffix="米" />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="组间竖向间距" value={stairsResult?.debug?.min_vertical_gap_m ?? 35} suffix="米" />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="走廊格数" value={stairsResult?.corridors?.count ?? 0} />
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                      <Statistic title="走廊段数" value={stairsResult?.corridors?.paths?.length ?? 0} />
                    </Col>
                  </Row>

                  {stairsResult?.debug?.used_max_feasible_count ? (
                    <Tag color="warning">
                      指定新增楼梯组 {stairsResult.debug.requested_group_count} 组，当前参数下生成 {stairsResult.debug.generated_group_count} 组，已按最大可行数量生成。
                    </Tag>
                  ) : null}
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="4. 建筑首层功能空间"
                extra={<Tag color={groundFloorResult ? "cyan" : "default"}>{groundFloorResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space orientation="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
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
                                onChange={(value) => {
                                  setGroundFloorParams((prev) => ({
                                    ...prev,
                                    units: {
                                      ...prev.units,
                                      [unit.key]: {
                                        ...(prev.units[unit.key] || {}),
                                        width: toNumber(value, unit.width),
                                      },
                                    },
                                  }));
                                  resetGroundFloorStage();
                                }}
                              />
                            </Col>
                            <Col span={12}>
                              <InputNumber
                                className="full-width"
                                min={1}
                                addonBefore="高"
                                value={groundFloorParams.units[unit.key]?.height}
                                onChange={(value) => {
                                  setGroundFloorParams((prev) => ({
                                    ...prev,
                                    units: {
                                      ...prev.units,
                                      [unit.key]: {
                                        ...(prev.units[unit.key] || {}),
                                        height: toNumber(value, unit.height),
                                      },
                                    },
                                  }));
                                  resetGroundFloorStage();
                                }}
                              />
                            </Col>
                          </Row>
                        </Card>
                      </Col>
                    ))}
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>随机尝试次数</Text>
                        <InputNumber
                          className="full-width"
                          min={1}
                          value={groundFloorParams.attempts}
                          onChange={(value) => {
                            setGroundFloorParams((prev) => ({ ...prev, attempts: toNumber(value, prev.attempts) }));
                            resetGroundFloorStage();
                          }}
                        />
                      </div>
                    </Col>
                  </Row>

                  <Space wrap>
                    <Tag color="cyan">避让操场、楼梯与走廊</Tag>
                    <Tag>支持宽高旋转候选</Tag>
                    <Tag>按面积从大到小放置</Tag>
                  </Space>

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

                  <Row gutter={[12, 12]}>
                    <Col xs={24} sm={12}>
                      <Statistic title="已放置空间" value={groundFloorResult?.spaces?.length ?? 0} />
                    </Col>
                    <Col xs={24} sm={12}>
                      <Statistic title="未放置空间" value={groundFloorResult?.failed_units?.length ?? 0} />
                    </Col>
                  </Row>
                  {groundFloorResult?.failed_units?.length ? (
                    <Tag color="warning">未放置：{groundFloorResult.failed_units.map((item) => item.name).join("、")}</Tag>
                  ) : null}
                </Space>
              </Card>

              <Card
                className="panel-card"
                title="5. 多层教室生成"
                extra={<Tag color={classroomResult ? "purple" : "default"}>{classroomResult ? "已生成" : "待生成"}</Tag>}
              >
                <Space orientation="vertical" size={18} style={{ width: "100%" }}>
                  <Row gutter={[12, 12]}>
                    {classroomFloorInputs.map((floor) => (
                      <Col xs={12} sm={6} key={floor.floorIndex}>
                        <div className="field-block">
                          <Text strong>{floor.label}</Text>
                          <InputNumber
                            className="full-width"
                            min={0}
                            value={classroomParams.floor_counts?.[floor.floorIndex] ?? defaultClassroomCountByFloor[floor.floorIndex] ?? 20}
                            onChange={(value) =>
                              setClassroomParams((prev) => ({
                                ...prev,
                                floor_counts: {
                                  ...(prev.floor_counts || {}),
                                  [floor.floorIndex]: toNumber(
                                    value,
                                    prev.floor_counts?.[floor.floorIndex] ?? defaultClassroomCountByFloor[floor.floorIndex] ?? 20,
                                  ),
                                },
                              }))
                            }
                          />
                        </div>
                      </Col>
                    ))}
                    <Col xs={24} sm={12}>
                      <div className="field-block">
                        <Text strong>离走廊最大距离（m）</Text>
                        <InputNumber
                          className="full-width"
                          min={0}
                          value={classroomParams.max_corridor_distance}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({
                              ...prev,
                              max_corridor_distance: toNumber(value, prev.max_corridor_distance ?? 5),
                            }))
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
                          value={classroomParams.min_edge_buffer}
                          onChange={(value) =>
                            setClassroomParams((prev) => ({
                              ...prev,
                              min_edge_buffer: toNumber(value, prev.min_edge_buffer ?? 2),
                            }))
                          }
                        />
                      </div>
                    </Col>
                  </Row>

                  <Space wrap>
                    <Tag color="purple">固定 12m × 8m</Tag>
                    <Tag>1F 至 4F 逐层数量</Tag>
                    <Tag>避让操场、楼梯间和走廊</Tag>
                    <Tag>仅避让操场</Tag>
                    <Tag>同层南北间距大于 24m</Tag>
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
                title="6. 活动空间与走道生成"
                extra={<Tag color={walkwayResult ? "magenta" : activityResult ? "blue" : "default"}>{walkwayResult ? "走道已生成" : activityResult ? "活动空间已生成" : "待生成"}</Tag>}
              >
                <Space orientation="vertical" size={16} style={{ width: "100%" }}>
                  <Space wrap>
                    <Tag color="blue">3F = 2F 教室未被 3F 教室重叠部分</Tag>
                    <Tag color="cyan">4F = 3F 教室未被 4F 教室重叠部分</Tag>
                    <Tag color="magenta">最短走道连接楼梯</Tag>
                    <Tag>教室连续两格接触面</Tag>
                    <Tag>楼梯与活动平台可作为走道部分</Tag>
                    <Tag>孤立活动空间自动接入最近目标</Tag>
                  </Space>
                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingActivitySpaces}
                    icon={<PlayCircleOutlined />}
                    onClick={handleGenerateActivitySpaces}
                  >
                    生成活动空间
                  </Button>
                  <Button
                    type="primary"
                    size="large"
                    block
                    loading={generatingWalkways}
                    icon={<ShareAltOutlined />}
                    onClick={handleGenerateWalkways}
                    disabled={!activityResult}
                  >
                    生成走道
                  </Button>
                  {activityResult?.floors?.length ? (
                    <Row gutter={[12, 12]}>
                      {activityResult.floors.map((floor) => (
                        <Col xs={24} sm={12} key={floor.floor_index}>
                          <Statistic title={floor.label} value={floor.count} suffix="格" />
                        </Col>
                      ))}
                    </Row>
                  ) : null}
                  {walkwayResult?.floors?.length ? (
                    <Row gutter={[12, 12]}>
                      {walkwayResult.floors.map((floor) => (
                        <Col xs={24} sm={12} key={floor.floor_index}>
                          <Statistic title={floor.label} value={floor.count} suffix="格" />
                        </Col>
                      ))}
                    </Row>
                  ) : null}
                </Space>
              </Card>

            </Col>

            <Col xs={24} xl={15} className="workspace-main">
              <Card className="panel-card result-card" title="结果总览">
                {siteResult ? (
                  <Space orientation="vertical" size={18} style={{ width: "100%" }}>
                    <div className="canvas-dock">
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
                            {Math.round(activeClassroomPlan.noise_score_sum ?? 0)}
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

                    <Space wrap>
                      <Tag color="gold">热力图：网格权重</Tag>
                      <Tag color="gold">金框：推荐操场</Tag>
                      <Tag color="success">绿框：当前操场</Tag>
                      <Tag color="geekblue">蓝色格子：走廊</Tag>
                      <Tag color="cyan">首层功能空间</Tag>
                      <Tag color="orange">F：固定楼梯</Tag>
                      <Tag color="red">S：新增楼梯</Tag>
                      {classroomFloorInputs.map((floor) => (
                        <Tag key={floor.floorIndex}>
                          <span
                            className="legend-swatch"
                            style={{
                              backgroundColor: classroomPalette[floor.floorIndex % classroomPalette.length],
                              borderColor: classroomStroke[floor.floorIndex % classroomStroke.length],
                            }}
                          />
                          {floor.floorIndex + 1}F 教室
                        </Tag>
                      ))}
                      {activityResult?.floors?.map((floor) => {
                        const paletteIndex = Math.max(0, floor.floor_index - 2) % activityPalette.length;
                        return (
                          <Tag key={`activity-legend-${floor.floor_index}`}>
                            <span
                              className="legend-swatch legend-swatch-dashed"
                              style={{
                                backgroundColor: activityPalette[paletteIndex],
                                borderColor: activityStroke[paletteIndex],
                              }}
                            />
                            {floor.label}
                          </Tag>
                        );
                      })}
                      {walkwayResult?.floors?.map((floor) => {
                        const paletteIndex = Math.max(0, floor.floor_index - 2) % walkwayPalette.length;
                        return (
                          <Tag key={`walkway-legend-${floor.floor_index}`}>
                            <span
                              className="legend-swatch"
                              style={{
                                backgroundColor: walkwayPalette[paletteIndex],
                                borderColor: walkwayStroke[paletteIndex],
                              }}
                            />
                            {floor.label}
                          </Tag>
                        );
                      })}
                    </Space>

                    <Card size="small" title="方案种子范围">
                      <Space orientation="vertical" size={10} style={{ width: "100%" }}>
                        <Row gutter={[12, 12]} align="middle">
                          <Col xs={24} sm={10}>
                            <Space.Compact className="full-width">
                              <Button disabled>起始</Button>
                              <InputNumber
                                className="full-width"
                                min={1}
                                step={1}
                                value={schemeSeedStart}
                                onChange={(value) => setSchemeSeedStart(toPositiveInteger(value, defaultSchemeSeed))}
                              />
                              <Button disabled>{`至 ${schemeSeedStart + SCHEME_BATCH_SIZE - 1}`}</Button>
                            </Space.Compact>
                          </Col>
                          <Col xs={24} sm={14}>
                            <Button
                              type="primary"
                              block
                              loading={generatingSeedScheme}
                              icon={<PlayCircleOutlined />}
                              onClick={handleGenerateSchemeBatch}
                            >
                              生成 10 个方案
                            </Button>
                          </Col>
                        </Row>
                        <Text type="secondary">
                          选择起始种子后生成连续 10 个方案；教室数量、走廊距离、边界缓冲等输入目标保持不变。
                        </Text>
                      </Space>
                    </Card>

                    {schemeBatch.length ? (
                      <Card size="small" title="10 个方案结果总览">
                        <Row gutter={[12, 12]}>
                          {schemeBatch.map((scheme) => {
                            const classroomCount =
                              scheme.classroom_result?.floors?.reduce((sum, floor) => sum + (floor.count || 0), 0) ?? 0;
                            const activityCount = scheme.activity_result?.count ?? 0;
                            const walkwayCount = scheme.walkway_result?.count ?? 0;
                            const metrics = scheme.metrics ?? calculateActivitySchemeMetrics(
                              scheme.classroom_result,
                              scheme.activity_result,
                              scheme.selected_classroom_plan_id ?? 1,
                              scheme.walkway_result,
                            );
                            const schemeScore = batchScoring.bySeed?.[scheme.seed]?.score;
                            const isBestScheme = batchScoring.bestSeed === scheme.seed;
                            return (
                              <Col xs={24} sm={12} lg={8} key={scheme.seed}>
                                <Card
                                  size="small"
                                  className={selectedSchemeSeed === scheme.seed ? "scheme-card-selected" : ""}
                                  title={`种子 ${scheme.seed}`}
                                  extra={
                                    <Space size={6}>
                                      {isBestScheme ? <Tag color="gold">最佳方案</Tag> : null}
                                      <Button size="small" onClick={() => setSelectedRadarSeed(scheme.seed)}>
                                        雷达图
                                      </Button>
                                      <Button size="small" type={selectedSchemeSeed === scheme.seed ? "primary" : "default"} onClick={() => handleSelectScheme(scheme)}>
                                        显示
                                      </Button>
                                    </Space>
                                  }
                                >
                                  <Space orientation="vertical" size={8} style={{ width: "100%" }}>
                                    <Text>教室：{classroomCount} 间</Text>
                                    <Text>活动空间：{activityCount} 格</Text>
                                    <Text>走道：{walkwayCount} 格</Text>
                                    <Text strong>综合得分：{Number.isFinite(schemeScore) ? schemeScore.toFixed(1) : "--"}</Text>
                                    <div className="scheme-metric-groups">
                                      {schemeMetricGroups.map((group) => (
                                        <div className="scheme-metric-group" key={group.title}>
                                          <Text className="scheme-metric-group-title" type="secondary">
                                            {group.title}
                                          </Text>
                                          {group.metrics.map((metric) => (
                                            <div className="scheme-metric-row" key={metric.key}>
                                              <Text type="secondary">{metric.label}</Text>
                                              <Text strong>{formatSchemeMetric(metrics[metric.key], metric.format)}</Text>
                                            </div>
                                          ))}
                                        </div>
                                      ))}
                                    </div>
                                  </Space>
                                </Card>
                              </Col>
                            );
                          })}
                        </Row>
                      </Card>
                    ) : null}

                    {schemeBatch.length ? (
                      <Card size="small" title="方案指标雷达图">
                        <Space direction="vertical" size={12} style={{ width: "100%" }}>
                          <Space wrap>
                            <Text strong>查看方案：</Text>
                            <Segmented
                              options={schemeBatch.map((scheme) => ({
                                label: `种子 ${scheme.seed}`,
                                value: scheme.seed,
                              }))}
                              value={selectedRadarScheme?.seed}
                              onChange={(value) => setSelectedRadarSeed(Number(value))}
                            />
                          </Space>
                          <Space wrap>
                            <Text strong>叠加对比：</Text>
                            <Switch checked={compareRadarEnabled} onChange={setCompareRadarEnabled} />
                            <Segmented
                              options={schemeBatch.map((scheme) => ({
                                label: `种子 ${scheme.seed}`,
                                value: scheme.seed,
                              }))}
                              value={selectedCompareRadarScheme?.seed}
                              onChange={(value) => setCompareRadarSeed(Number(value))}
                              disabled={!compareRadarEnabled}
                            />
                          </Space>
                          {selectedRadarScheme ? (
                            <svg width="100%" viewBox="0 0 520 360" role="img" aria-label="方案雷达图">
                              {(() => {
                                const centerX = 180;
                                const centerY = 180;
                                const radius = 120;
                                const labels = schemeMetricScoringRules.map((rule) =>
                                  schemeMetricGroups.flatMap((group) => group.metrics).find((metric) => metric.key === rule.key)?.label ?? rule.key,
                                );
                                const count = schemeMetricScoringRules.length;
                                const levels = [0.2, 0.4, 0.6, 0.8, 1];
                                const points = schemeMetricScoringRules.map((rule, index) => {
                                  const range = radarMetricRange.find((item) => item.key === rule.key);
                                  const score = getRadarMetricScore(
                                    selectedRadarScheme?.metrics?.[rule.key],
                                    rule,
                                    range?.min ?? null,
                                    range?.max ?? null,
                                  );
                                  const angle = (-Math.PI / 2) + (index * 2 * Math.PI) / count;
                                  return {
                                    x: centerX + Math.cos(angle) * radius * score,
                                    y: centerY + Math.sin(angle) * radius * score,
                                    axisX: centerX + Math.cos(angle) * radius,
                                    axisY: centerY + Math.sin(angle) * radius,
                                    labelX: centerX + Math.cos(angle) * (radius + 26),
                                    labelY: centerY + Math.sin(angle) * (radius + 26),
                                  };
                                });
                                const comparePoints =
                                  compareRadarEnabled && selectedCompareRadarScheme
                                    ? schemeMetricScoringRules.map((rule, index) => {
                                        const range = radarMetricRange.find((item) => item.key === rule.key);
                                        const score = getRadarMetricScore(
                                          selectedCompareRadarScheme?.metrics?.[rule.key],
                                          rule,
                                          range?.min ?? null,
                                          range?.max ?? null,
                                        );
                                        const angle = (-Math.PI / 2) + (index * 2 * Math.PI) / count;
                                        return {
                                          x: centerX + Math.cos(angle) * radius * score,
                                          y: centerY + Math.sin(angle) * radius * score,
                                        };
                                      })
                                    : null;
                                const polygon = points.map((p) => `${p.x},${p.y}`).join(" ");
                                const comparePolygon = comparePoints?.map((p) => `${p.x},${p.y}`).join(" ");
                                return (
                                  <>
                                    {levels.map((level) => {
                                      const ring = points
                                        .map((p) => `${centerX + (p.axisX - centerX) * level},${centerY + (p.axisY - centerY) * level}`)
                                        .join(" ");
                                      return <polygon key={`ring-${level}`} points={ring} fill="none" stroke="#e5e7eb" strokeWidth="1" />;
                                    })}
                                    {points.map((p, index) => (
                                      <g key={`axis-${index}`}>
                                        <line x1={centerX} y1={centerY} x2={p.axisX} y2={p.axisY} stroke="#d1d5db" strokeWidth="1" />
                                        <text x={p.labelX} y={p.labelY} fontSize="11" textAnchor="middle" fill="#334155">
                                          {labels[index]}
                                        </text>
                                      </g>
                                    ))}
                                    {comparePolygon ? (
                                      <polygon points={comparePolygon} fill="rgba(249,115,22,0.24)" stroke="#ea580c" strokeWidth="2" />
                                    ) : null}
                                    <polygon points={polygon} fill="rgba(59,130,246,0.28)" stroke="#2563eb" strokeWidth="2" />
                                  </>
                                );
                              })()}
                              <text x="360" y="70" fontSize="14" fill="#0f172a">种子 {selectedRadarScheme.seed}</text>
                              <text x="360" y="98" fontSize="13" fill="#475569">
                                综合得分：{Number.isFinite(batchScoring.bySeed?.[selectedRadarScheme.seed]?.score) ? batchScoring.bySeed[selectedRadarScheme.seed].score.toFixed(1) : "--"}
                              </text>
                              {compareRadarEnabled && selectedCompareRadarScheme ? (
                                <text x="360" y="124" fontSize="13" fill="#9a3412">
                                  对比：种子 {selectedCompareRadarScheme.seed}
                                </text>
                              ) : null}
                            </svg>
                          ) : null}
                        </Space>
                      </Card>
                    ) : null}

                    <Card size="small" title="Rhino 模型输出">
                      <Space orientation="vertical" size={10} style={{ width: "100%" }}>
                        <Button
                          type="primary"
                          block
                          loading={exportingRhino}
                          icon={<DownloadOutlined />}
                          onClick={handleExportRhinoModel}
                          disabled={!siteResult || !selectedPlayground || !stairsResult || (!schemeBatch.length && (!classroomResult || !walkwayResult))}
                        >
                          导出当前方案 Rhino 3DM 模型
                        </Button>
                        <Text type="secondary">
                          导出内容只包含结果总览当前选择的方案，并按功能使用不同颜色图层。
                        </Text>
                      </Space>
                    </Card>

                    <Collapse
                      size="small"
                      items={[
                        {
                          key: "site-playground",
                          label: "场地与操场",
                          children: (
                          <Space orientation="vertical" size={6}>
                            <Text>边界点数：{siteResult.boundary?.length ?? 0}</Text>
                            <Text>有效网格：{siteResult.valid_cells?.length ?? 0}</Text>
                            <Text>
                              权重范围：{siteResult.cell_weights?.min ?? 0} - {siteResult.cell_weights?.max ?? 0}
                            </Text>
                            <Text>推荐操场：{recommendedPlaygroundId ? `方案 ${recommendedPlaygroundId}` : "暂无"}</Text>
                            <Text>当前操场：{selectedPlaygroundId ? `方案 ${selectedPlaygroundId}` : "未选择"}</Text>
                          </Space>
                          ),
                        },
                        {
                          key: "stairs-classrooms",
                          label: "楼梯、走廊与教室",
                          children: (
                          <Space orientation="vertical" size={6}>
                            <Text>固定楼梯数：{stairsResult?.debug?.fixed_stair_count ?? 0}</Text>
                            <Text>走廊格数：{stairsResult?.debug?.corridor_cell_count ?? 0}</Text>
                            <Text>当前楼层：{activeFloor?.label ?? "--"}</Text>
                            <Text>当前楼层教室数：{activeFloor?.count ?? 0}</Text>
                            <Text>候选教室总数：{classroomResult?.debug?.ranked_candidate_count ?? 0}</Text>
                            <Text>当前方案种子：{classroomResult?.generation?.classroom?.seed ?? schemeSeed}</Text>
                            <Text>活动空间格数：{activityResult?.count ?? 0}</Text>
                            <Text>走道格数：{walkwayResult?.count ?? 0}</Text>
                          </Space>
                          ),
                        },
                        {
                          key: "ground-floor-detail",
                          label: "首层功能空间详情",
                          children: groundFloorResult?.spaces?.length ? (
                            <Space orientation="vertical" size={8} style={{ width: "100%" }}>
                              {groundFloorResult.spaces.map((space) => (
                                <Text key={space.id}>
                                  {space.name}：origin ({space.origin[0]}, {space.origin[1]})，尺寸 {space.width} × {space.height}，面积 {space.area} 格
                                </Text>
                              ))}
                              {groundFloorResult.failed_units?.length ? (
                                <Text type="warning">
                                  未放置：{groundFloorResult.failed_units.map((item) => item.name).join("、")}
                                </Text>
                              ) : null}
                            </Space>
                          ) : (
                            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有生成首层功能空间" />
                          ),
                        },
                        {
                          key: "classroom-detail",
                          label: "楼层教室详情",
                          children: classroomResult?.floors?.length ? (
                            <Space orientation="vertical" size={8} style={{ width: "100%" }}>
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
                                          方案 {option.id}：{option.count} 间，噪音 {Math.round(option.noise_score_sum ?? 0)}
                                        </Tag>
                                      ))}
                                    </Space>
                                  ) : null}
                                </>
                              ) : null}
                            </Space>
                          ) : (
                            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有生成教室" />
                          ),
                        },
                        {
                          key: "activity-detail",
                          label: "活动空间详情",
                          children: activityResult?.floors?.length ? (
                            <Space orientation="vertical" size={8} style={{ width: "100%" }}>
                              {activityResult.floors.map((floor) => (
                                <Text key={floor.floor_index}>
                                  {floor.label}：{floor.count} 格，{floor.unit_count ?? floor.units?.length ?? 0} 个单元
                                </Text>
                              ))}
                              <Text type="secondary">
                                教室至最近活动空间平均距离：
                                {activitySchemeMetrics.averageNearestDistance === null || activitySchemeMetrics.averageNearestDistance === undefined
                                  ? "--"
                                  : activitySchemeMetrics.averageNearestDistance.toFixed(1)}
                                m
                              </Text>
                              <Text type="secondary">
                                活动空间联通率：
                                {activitySchemeMetrics.connectivityRate === null || activitySchemeMetrics.connectivityRate === undefined
                                  ? "--"
                                  : `${Math.round(activitySchemeMetrics.connectivityRate * 100)}%`}
                                {activitySchemeMetrics.totalUnitCount
                                  ? `（${activitySchemeMetrics.connectedUnitCount}/${activitySchemeMetrics.totalUnitCount}）`
                                  : ""}
                              </Text>
                            </Space>
                          ) : (
                            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有生成活动空间" />
                          ),
                        },
                        {
                          key: "walkway-detail",
                          label: "走道详情",
                          children: walkwayResult?.floors?.length ? (
                            <Space orientation="vertical" size={8} style={{ width: "100%" }}>
                              {walkwayResult.floors.map((floor) => (
                                <Text key={floor.floor_index}>
                                  {floor.label}：{floor.generated ? `${floor.count} 格，连接目标 ${floor.terminal_count} 个` : floor.error || "未生成"}
                                </Text>
                              ))}
                            </Space>
                          ) : (
                            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有生成走道" />
                          ),
                        },
                      ]}
                    />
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

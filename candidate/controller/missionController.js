/**
 * Deterministic collision-checked mission controller for the ATLAS-6R.
 */

const GRID_STEP = 0.10;
const COLLISION_MARGIN = 0.002;
const MOTION_SPEED_SCALE = 1.0;

function requireTool(result, operation) {
  if (!result?.ok) {
    throw new Error(`${operation} failed (${result?.code || 'UNKNOWN'}): ${result?.message || 'No details returned.'}`);
  }
  return result.data;
}

function axisValues(min, max, points) {
  const values = [];
  const first = Math.ceil(min / GRID_STEP) * GRID_STEP;
  for (let value = first; value <= max + 1e-9; value += GRID_STEP) {
    values.push(Number(value.toFixed(5)));
  }
  for (const point of points) {
    if (point >= min && point <= max) values.push(Number(point.toFixed(5)));
  }
  return [...new Set(values)].sort((a, b) => a - b);
}

function makeMinHeap() {
  const values = [];
  return {
    get size() {
      return values.length;
    },
    push(value) {
      values.push(value);
      let i = values.length - 1;
      while (i > 0) {
        const parent = Math.floor((i - 1) / 2);
        if (values[parent].priority <= value.priority) break;
        values[i] = values[parent];
        i = parent;
      }
      values[i] = value;
    },
    pop() {
      const first = values[0];
      const last = values.pop();
      if (values.length && last) {
        let i = 0;
        while (true) {
          const left = i * 2 + 1;
          const right = left + 1;
          if (left >= values.length) break;
          const child = right < values.length && values[right].priority < values[left].priority
            ? right
            : left;
          if (values[child].priority >= last.priority) break;
          values[i] = values[child];
          i = child;
        }
        values[i] = last;
      }
      return first;
    },
  };
}

function jointCost(from, to) {
  return from.reduce((sum, angle, index) => sum + Math.abs(angle - to[index]), 0);
}

function distance(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

function planCollisionFreePath(tools, startJoints, startPosition, goalPosition, workspace, obstacles) {
  const minX = Math.max(workspace.xMin + 0.06, 0.05);
  const maxX = Math.min(workspace.xMax - 0.06, 0.82);
  const minY = Math.max(workspace.yMin + 0.08, -0.72);
  const maxY = Math.min(workspace.yMax - 0.08, 0.72);
  const minZ = Math.max(workspace.zMin + 0.16, 0.16);
  const maxZ = Math.min(workspace.zMax - 0.10, 1.02);
  const obstacleClearanceHeights = obstacles.map((obstacle) => {
    const height = obstacle.type === 'cylinder' ? obstacle.height : obstacle.size[2];
    return obstacle.position[2] + height * 0.5 + 0.12;
  });
  const axes = [
    axisValues(minX, maxX, [startPosition[0], goalPosition[0]]),
    axisValues(minY, maxY, [startPosition[1], goalPosition[1]]),
    axisValues(minZ, maxZ, [startPosition[2], goalPosition[2], ...obstacleClearanceHeights]),
  ];
  const [xs, ys, zs] = axes;
  const positionId = (ix, iy, iz) => (ix * ys.length + iy) * zs.length + iz;
  const startIndex = [
    xs.indexOf(Number(startPosition[0].toFixed(5))),
    ys.indexOf(Number(startPosition[1].toFixed(5))),
    zs.indexOf(Number(startPosition[2].toFixed(5))),
  ];
  const goalIndex = [
    xs.indexOf(Number(goalPosition[0].toFixed(5))),
    ys.indexOf(Number(goalPosition[1].toFixed(5))),
    zs.indexOf(Number(goalPosition[2].toFixed(5))),
  ];
  if ([...startIndex, ...goalIndex].some((index) => index < 0)) {
    throw new Error('Path endpoints are outside the searchable workspace.');
  }
  const pointFor = (ix, iy, iz) => [xs[ix], ys[iy], zs[iz]];
  const startId = positionId(...startIndex);
  const goalId = positionId(...goalIndex);
  const configurationCache = new Map();
  const stateKey = (id, branch) => `${id}:${branch}`;

  configurationCache.set(startId, [startJoints]);
  function configurationsFor(ix, iy, iz) {
    const id = positionId(ix, iy, iz);
    if (configurationCache.has(id)) return configurationCache.get(id);
    const position = pointFor(ix, iy, iz);
    const ik = tools.solveIK({ position, yaw: 0 }, { seedJoints: startJoints });
    const configs = [];
    if (ik.ok) {
      for (const solution of ik.data.allSolutions) {
        const checked = tools.checkCollision(solution.joints, { safetyMargin: COLLISION_MARGIN });
        if (!checked.ok) {
          throw new Error(`Collision check failed (${checked.code}): ${checked.message}`);
        }
        if (!checked.data.colliding) configs.push(solution.joints);
      }
    }
    configurationCache.set(id, configs);
    return configs;
  }

  const heap = makeMinHeap();
  const startPositionId = positionId(...startIndex);
  const startKey = stateKey(startPositionId, 0);
  heap.push({ id: startPositionId, branch: 0, priority: distance(startPosition, goalPosition) * 8 });
  const costs = new Map([[startKey, 0]]);
  const previous = new Map();
  const closed = new Set();
  let finalKey = null;
  let expanded = 0;

  while (heap.size > 0 && expanded < 6500) {
    const current = heap.pop();
    const currentKey = stateKey(current.id, current.branch);
    if (closed.has(currentKey)) continue;
    closed.add(currentKey);
    expanded += 1;
    const cz = current.id % zs.length;
    const cx = Math.floor(current.id / (ys.length * zs.length));
    const cy = Math.floor(current.id / zs.length) % ys.length;
    const currentPosition = pointFor(cx, cy, cz);
    const currentConfigs = configurationsFor(cx, cy, cz);
    const currentJoints = currentConfigs[current.branch];
    if (!currentJoints) continue;

    if (current.id === goalId) {
      finalKey = currentKey;
      break;
    }

    for (let dx = -1; dx <= 1; dx++) {
      for (let dy = -1; dy <= 1; dy++) {
        for (let dz = -1; dz <= 1; dz++) {
          if (dx === 0 && dy === 0 && dz === 0) continue;
          const nx = cx + dx;
          const ny = cy + dy;
          const nz = cz + dz;
          if (nx < 0 || nx >= xs.length || ny < 0 || ny >= ys.length || nz < 0 || nz >= zs.length) continue;
          const nextPosition = pointFor(nx, ny, nz);
          if (distance(currentPosition, nextPosition) > GRID_STEP * 1.75) continue;
          const nextId = positionId(nx, ny, nz);
          const nextConfigs = configurationsFor(nx, ny, nz);
          for (let branch = 0; branch < nextConfigs.length; branch++) {
            const nextKey = stateKey(nextId, branch);
            if (closed.has(nextKey)) continue;
            const checked = tools.checkCollision(
              { fromJoints: currentJoints, toJoints: nextConfigs[branch] },
              { safetyMargin: COLLISION_MARGIN }
            );
            if (!checked.ok) {
              throw new Error(`Swept collision check failed (${checked.code}): ${checked.message}`);
            }
            if (checked.data.colliding) continue;
            const tentative = costs.get(currentKey) + jointCost(currentJoints, nextConfigs[branch]);
            if (tentative >= (costs.get(nextKey) ?? Infinity)) continue;
            costs.set(nextKey, tentative);
            previous.set(nextKey, currentKey);
            heap.push({
              id: nextId,
              branch,
              priority: tentative + distance(nextPosition, goalPosition) * 8,
            });
          }
        }
      }
    }
  }

  if (!finalKey) {
    throw new Error(`No collision-free route found after checking ${expanded} waypoint states.`);
  }

  const statePath = [finalKey];
  while (statePath[statePath.length - 1] !== startKey) {
    const parent = previous.get(statePath[statePath.length - 1]);
    if (!parent) throw new Error('Path reconstruction failed.');
    statePath.push(parent);
  }
  statePath.reverse();
  return statePath.slice(1).map((key) => {
    const [idText, branchText] = key.split(':');
    const id = Number(idText);
    const branch = Number(branchText);
    const iz = id % zs.length;
    const ix = Math.floor(id / (ys.length * zs.length));
    const iy = Math.floor(id / zs.length) % ys.length;
    return { position: pointFor(ix, iy, iz), joints: configurationsFor(ix, iy, iz)[branch] };
  });
}

function executePath(tools, path, startJoints) {
  let current = startJoints;
  let cursor = 0;
  while (cursor < path.length) {
    let next = path.length - 1;
    while (next > cursor) {
      const checked = tools.checkCollision(
        { fromJoints: current, toJoints: path[next].joints },
        { safetyMargin: COLLISION_MARGIN }
      );
      if (!checked.ok) {
        throw new Error(`Path verification failed (${checked.code}): ${checked.message}`);
      }
      if (!checked.data.colliding) break;
      next -= 1;
    }
    const move = tools.moveJoints(path[next].joints, { speedScale: MOTION_SPEED_SCALE });
    requireTool(move, 'moveJoints');
    current = path[next].joints;
    cursor = next + 1;
  }
}

function moveLinear(tools, position, yaw = 0) {
  requireTool(
    tools.moveToPose({ position, yaw }, { mode: 'linear', speedScale: MOTION_SPEED_SCALE }),
    'moveToPose(linear)'
  );
}

export async function runMission(tools, context = {}) {
  const env = requireTool(tools.scanEnvironment(), 'scanEnvironment');
  const destination = env.destination;
  const object = requireTool(tools.getObjectPose(destination.targetObjectId), 'getObjectPose');
  const initialState = requireTool(tools.getRobotState(), 'getRobotState');
  const sourceApproach = [object.position[0], object.position[1], object.position[2] + 0.14];
  const destinationApproach = [
    destination.position[0],
    destination.position[1],
    destination.position[2] + 0.14,
  ];
  const planned = [initialState.endEffectorPose.position];

  const sourcePath = planCollisionFreePath(
    tools,
    initialState.joints,
    initialState.endEffectorPose.position,
    sourceApproach,
    env.workspace,
    env.obstacles
  );
  executePath(tools, sourcePath, initialState.joints);
  planned.push(...sourcePath.map((waypoint) => waypoint.position));
  tools.setPlannedPath(planned);

  moveLinear(tools, object.position);
  let grasped = false;
  for (let attempt = 0; attempt < 3; attempt++) {
    const close = tools.closeGripper();
    const inspection = requireTool(tools.inspectGripper(), 'inspectGripper');
    if (close.ok && inspection.holdingObjectId === object.id) {
      grasped = true;
      break;
    }
    if (close.code !== 'GRIPPER_SLIP_FAULT') {
      throw new Error(`closeGripper failed (${close.code}): ${close.message}`);
    }
    requireTool(tools.openGripper(), 'openGripper after slip');
  }
  if (!grasped) throw new Error('Gripper did not hold the target after three grasp attempts.');

  moveLinear(tools, sourceApproach);
  const heldState = requireTool(tools.getRobotState(), 'getRobotState after grasp');
  const destinationPath = planCollisionFreePath(
    tools,
    heldState.joints,
    heldState.endEffectorPose.position,
    destinationApproach,
    env.workspace,
    env.obstacles
  );
  executePath(tools, destinationPath, heldState.joints);
  planned.push(...destinationPath.map((waypoint) => waypoint.position));
  tools.setPlannedPath(planned);

  moveLinear(tools, destination.position);
  const beforeRelease = requireTool(tools.inspectGripper(), 'inspectGripper before release');
  if (beforeRelease.holdingObjectId !== object.id) {
    throw new Error(`Expected to hold ${object.id} before release; found ${beforeRelease.holdingObjectId || 'nothing'}.`);
  }
  requireTool(tools.openGripper(), 'openGripper at destination');
  const missionStatus = requireTool(tools.getMissionStatus(), 'getMissionStatus');
  return {
    controller: 'collision-checked-grid-search',
    scenarioId: env.scenarioId,
    seed: context.seed ?? env.seed,
    missionStatus,
  };
}

export default runMission;

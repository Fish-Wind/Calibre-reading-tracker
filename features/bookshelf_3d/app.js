/* 参数化纯 Three.js 3D 书架：根据书本数量动态扩列/扩层 + 四向滚动浏览 + 封面/书脊/封底拆解贴图 */
(() => {
  const STORAGE_KEY = "calibre_tracker_three_shelf_v1";
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}"); } catch (e) {}

  const stage = document.getElementById("stage");
  const canvas = document.getElementById("shelfCanvas");
  const sidebar = document.getElementById("sidebar");
  const rankList = document.getElementById("rankList");
  const dimBadge = document.getElementById("shelfDimBadge");

  const G = SHELF_PARAMS.geometry;
  const L = SHELF_PARAMS.layout;
  const M = SHELF_PARAMS.materials;
  const LT = SHELF_PARAMS.lighting;

  let currentFilter = "all";
  let layoutMode = "auto"; // "auto" | "wide" | "tall"
  let selectedBook = null;
  let lastClickInfo = { id: null, ts: 0 };

  const books = RAW_BOOKS.map((b, i) => {
    const st = saved[b.id] || {};
    return {
      ...b,
      is_completed: typeof st.is_completed === "boolean" ? st.is_completed : !!b.is_completed,
      pose: st.pose || "shelf", // "shelf" | "front" | "back"
      idx: i,
      mesh: null,
      slotPos: new THREE.Vector3(),
      targetPos: new THREE.Vector3(),
      targetRotY: 0,
    };
  });

  function saveState() {
    const out = {};
    books.forEach(b => { out[b.id] = { is_completed: b.is_completed, pose: b.pose }; });
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(out)); } catch (e) {}
  }

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
  }

  // ===== Three.js Scene =====
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(LT.background || "#10141a");

  const camera = new THREE.PerspectiveCamera(42, Math.max(1, stage.clientWidth) / Math.max(1, stage.clientHeight), 0.05, 40);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  // Lights driven by bookshelf_params.json
  scene.add(new THREE.AmbientLight(LT.ambient_color, LT.ambient_intensity));
  const keyLight = new THREE.DirectionalLight(LT.key_color, LT.key_intensity);
  keyLight.position.set(2.4, 3.2, 4.0);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(LT.fill_color, LT.fill_intensity);
  fillLight.position.set(-2.6, 1.8, 2.8);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(LT.rim_color, LT.rim_intensity);
  rimLight.position.set(0.4, 2.6, -2.5);
  scene.add(rimLight);

  // ===== Procedural Walnut Wood Texture (from Blender params) =====
  function makeWoodTexture(baseHex, darkHex, lightHex, repeatX = 2, repeatY = 1) {
    const w = 512, h = 256;
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const ctx = c.getContext("2d");
    const grd = ctx.createLinearGradient(0, 0, 0, h);
    grd.addColorStop(0, darkHex);
    grd.addColorStop(0.5, baseHex);
    grd.addColorStop(1, lightHex);
    ctx.fillStyle = grd;
    ctx.fillRect(0, 0, w, h);

    // Subtle organic wood grain lines
    for (let i = 0; i < 95; i++) {
      const y = (i / 95) * h + Math.sin(i * 1.7) * 3;
      ctx.strokeStyle = i % 3 === 0 ? "rgba(20,10,4,0.22)" : "rgba(255,220,180,0.08)";
      ctx.lineWidth = 1 + (i % 3);
      ctx.beginPath();
      for (let x = 0; x <= w; x += 16) {
        const wy = y + Math.sin(x * 0.015 + i * 0.4) * 3.5;
        if (x === 0) ctx.moveTo(x, wy);
        else ctx.lineTo(x, wy);
      }
      ctx.stroke();
    }
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatX, repeatY);
    return tex;
  }

  const woodTex = makeWoodTexture(M.wood_base, M.wood_dark, M.wood_light, 2, 1);
  const backTex = makeWoodTexture(M.back_base, "#2b1c12", M.wood_dark, 2, 2);
  const woodMat = new THREE.MeshStandardMaterial({ map: woodTex, roughness: M.wood_roughness, metalness: 0.04 });
  const backMat = new THREE.MeshStandardMaterial({ map: backTex, roughness: M.back_roughness, metalness: 0.02 });
  const brassMat = new THREE.MeshStandardMaterial({
    color: M.brass_color,
    metalness: M.brass_metalness,
    roughness: M.brass_roughness,
  });
  const pagesMat = new THREE.MeshStandardMaterial({ color: M.pages_color, roughness: 0.88 });

  const shelfGroup = new THREE.Group();
  const booksGroup = new THREE.Group();
  scene.add(shelfGroup);
  scene.add(booksGroup);

  const texLoader = new THREE.TextureLoader();
  function makeFaceMat(uri, fallbackHex) {
    if (!uri) {
      return new THREE.MeshStandardMaterial({ color: fallbackHex || "#334155", roughness: 0.55 });
    }
    const tex = texLoader.load(uri);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    return new THREE.MeshStandardMaterial({ map: tex, roughness: 0.45, metalness: 0.03 });
  }

  // Build book meshes once (local origin at book center; +Z = spine facing camera when on shelf!)
  books.forEach(b => {
    const h = L.default_book_height;
    const d = L.default_book_depth;
    const t = Math.max(0.028, Math.min(0.056, d * Math.max(0.14, b.spine_ratio || 0.14) * 1.45));
    const geo = new THREE.BoxGeometry(t, h, d);
    // BoxGeometry material order: +X, -X, +Y, -Y, +Z, -Z
    // +X = front cover, -X = back cover, +Y = top pages, -Y = bottom pages, +Z = spine (faces viewer on shelf), -Z = fore-edge pages
    const mats = [
      makeFaceMat(b.front_uri, b.dominant_hex),
      makeFaceMat(b.back_uri, b.dominant_hex),
      pagesMat,
      pagesMat,
      makeFaceMat(b.spine_uri, b.dominant_hex),
      pagesMat,
    ];
    const mesh = new THREE.Mesh(geo, mats);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.book = b;
    b.mesh = mesh;
    b.dims = { t, h, d };
    booksGroup.add(mesh);
  });

  // ===== Dynamic Layout Computation (no hardcoded 30-slot limit!) =====
  let shelfBounds = { w: 1.6, h: 0.9, d: G.shelf_depth, cols: L.min_cols, rows: L.min_rows };

  function computeGrid(count, mode) {
    const n = Math.max(1, count);
    if (mode === "tall") {
      const cols = Math.max(4, L.min_cols);
      const rows = Math.max(L.min_rows, Math.ceil(n / cols));
      return { cols, rows };
    }
    if (mode === "wide") {
      const rows = Math.max(L.min_rows, Math.ceil(n / Math.max(L.max_cols, 12)));
      const cols = Math.max(L.min_cols, Math.ceil(n / rows));
      return { cols, rows };
    }
    // "auto": expand rightward up to max_cols, then grow rows upward
    const cols = Math.max(L.min_cols, Math.min(L.max_cols, Math.ceil(Math.sqrt(n * 2.4))));
    const rows = Math.max(L.min_rows, Math.ceil(n / cols));
    return { cols, rows };
  }

  function clearGroup(group) {
    while (group.children.length) {
      const child = group.children.pop();
      if (child.geometry) child.geometry.dispose();
    }
  }

  function addBox(group, w, h, d, x, y, z, mat) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    mesh.position.set(x, y, z);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
  }

  function rebuildShelf() {
    clearGroup(shelfGroup);
    const { cols, rows } = computeGrid(books.length, layoutMode);
    const T = G.plank_thickness;
    const ST = G.side_thickness;
    const D = G.shelf_depth;
    const innerW = cols * G.cell_width + G.padding_x * 2;
    const totalW = innerW + ST * 2;
    const totalH = rows * G.row_height + (rows + 1) * T;

    // Left / right / back panels
    addBox(shelfGroup, ST, totalH, D, -totalW / 2 + ST / 2, totalH / 2, 0, woodMat);
    addBox(shelfGroup, ST, totalH, D, totalW / 2 - ST / 2, totalH / 2, 0, woodMat);
    addBox(shelfGroup, innerW, totalH, G.back_thickness, 0, totalH / 2, -D / 2 + G.back_thickness / 2, backMat);

    // Crown molding on top
    addBox(
      shelfGroup,
      totalW + G.crown_overhang_x * 2,
      G.crown_height,
      D + G.crown_overhang_y,
      0,
      totalH + G.crown_height / 2,
      G.crown_overhang_y / 2,
      woodMat
    );

    // Horizontal planks + brass front lip accents
    for (let r = 0; r <= rows; r++) {
      const y = r * (G.row_height + T) + T / 2;
      addBox(shelfGroup, totalW, T, D, 0, y, 0, woodMat);
      if (r > 0 && r < rows) {
        addBox(shelfGroup, innerW, G.brass_lip_height, G.brass_lip_depth, 0, y, D / 2 + G.brass_lip_depth / 2, brassMat);
      }
    }

    // Center camera bounds
    shelfBounds = { w: totalW, h: totalH, d: D, cols, rows };
    dimBadge.textContent = `${books.length} 本书 · 动态 ${rows} 层 × ${cols} 列`;

    // Position every book into its dynamic slot (top row filled first, left to right)
    books.forEach((b, idx) => {
      const rowFromTop = Math.floor(idx / cols);
      const col = idx % cols;
      const r = rows - 1 - rowFromTop;
      const slotX = -innerW / 2 + G.padding_x + G.cell_width * (col + 0.5);
      const floorY = r * (G.row_height + T) + T;
      const bookY = floorY + b.dims.h / 2;
      const slotZ = 0.015;
      b.slotPos.set(slotX, bookY, slotZ);
      applyBookPoseTarget(b, false);
    });

    clampCameraTarget();
  }

  function applyBookPoseTarget(b, snap = false) {
    if (b.pose === "front") {
      b.targetPos.set(b.slotPos.x, b.slotPos.y + 0.015, b.slotPos.z + 0.22);
      b.targetRotY = -Math.PI / 2 + 0.16; // +X front cover faces camera (+Z)
    } else if (b.pose === "back") {
      b.targetPos.set(b.slotPos.x, b.slotPos.y + 0.015, b.slotPos.z + 0.22);
      b.targetRotY = Math.PI / 2 - 0.16; // -X back cover faces camera (+Z)
    } else {
      b.targetPos.copy(b.slotPos);
      b.targetRotY = 0; // +Z spine faces camera (+Z)
    }
    if (snap && b.mesh) {
      b.mesh.position.copy(b.targetPos);
      b.mesh.rotation.y = b.targetRotY;
    }
  }

  // ===== 4-Way Scroll / Pan Camera =====
  const camTarget = new THREE.Vector3(0, 0.35, 0);
  const camCur = new THREE.Vector3(0, 0.35, 0);
  let camDist = 1.65;
  let camDistTarget = 1.65;

  function clampCameraTarget() {
    const padX = Math.max(0.25, shelfBounds.w * 0.12);
    const padY = Math.max(0.18, shelfBounds.h * 0.14);
    const halfW = shelfBounds.w / 2;
    camTarget.x = Math.max(-halfW - padX * 0.25, Math.min(halfW + padX * 0.25, camTarget.x));
    camTarget.y = Math.max(0.15, Math.min(shelfBounds.h - 0.12 + padY * 0.25, camTarget.y));
    camDistTarget = Math.max(0.85, Math.min(Math.max(4.5, shelfBounds.w * 1.4), camDistTarget));
  }

  function resetCamera() {
    camTarget.set(0, shelfBounds.h * 0.52, 0);
    camDistTarget = Math.max(1.45, Math.min(3.8, shelfBounds.w * 0.92));
    clampCameraTarget();
  }

  // Pointer & wheel interaction
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let dragging = false;
  let dragMoved = false;
  let lastX = 0, lastY = 0;

  canvas.addEventListener("pointerdown", e => {
    dragging = true;
    dragMoved = false;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });

  canvas.addEventListener("pointermove", e => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) dragMoved = true;
    lastX = e.clientX;
    lastY = e.clientY;
    const scale = camDist * 0.00145;
    camTarget.x -= dx * scale;
    camTarget.y += dy * scale;
    clampCameraTarget();
  });

  canvas.addEventListener("pointerup", e => {
    if (!dragging) return;
    dragging = false;
    if (!dragMoved) handleBookClick(e);
  });

  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    if (e.ctrlKey) {
      camDistTarget += e.deltaY * 0.0018;
    } else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      camTarget.x += ((e.shiftKey ? e.deltaY : e.deltaX) || 0) * camDist * 0.0011;
    } else {
      camTarget.y -= e.deltaY * camDist * 0.0011;
    }
    clampCameraTarget();
  }, { passive: false });

  function handleBookClick(e) {
    const rect = canvas.getBoundingClientRect();
    pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObjects(booksGroup.children, false);
    if (!hits.length) return;
    const b = hits[0].object.userData.book;
    if (!b) return;

    const now = performance.now();
    if (lastClickInfo.id === b.id && now - lastClickInfo.ts < 360) {
      openModal(b);
      lastClickInfo = { id: null, ts: 0 };
      return;
    }
    lastClickInfo = { id: b.id, ts: now };

    const order = ["shelf", "front", "back"];
    b.pose = order[(order.indexOf(b.pose) + 1) % order.length];
    applyBookPoseTarget(b, false);
    saveState();
  }

  // ===== Sidebar Ranking & Modal =====
  function renderRank() {
    const list = books.filter(b => currentFilter === "all" || (currentFilter === "done" ? b.is_completed : !b.is_completed));
    document.getElementById("statCount").textContent = `完结 ${books.filter(b => b.is_completed).length} / ${books.length}`;
    rankList.innerHTML = "";
    list.forEach((b, i) => {
      const el = document.createElement("div");
      el.className = "rank-item";
      const rc = i === 0 ? "r1" : (i === 1 ? "r2" : (i === 2 ? "r3" : ""));
      el.innerHTML = `<div class="medal ${rc}">${i + 1}</div><div class="rank-info"><div class="rank-name">${escapeHtml(b.title)}</div><div class="rank-sub">${escapeHtml(b.author)} · ${escapeHtml(b.duration_text)} · ${b.sessions}次</div></div><button class="rank-toggle ${b.is_completed ? "done" : "todo"}">${b.is_completed ? "已完结" : "未完结"}</button>`;
      el.querySelector(".rank-toggle").onclick = ev => {
        ev.stopPropagation();
        b.is_completed = !b.is_completed;
        renderRank();
        saveState();
      };
      el.onclick = () => {
        b.pose = "front";
        applyBookPoseTarget(b, false);
        camTarget.x = b.slotPos.x;
        camTarget.y = b.slotPos.y;
        camDistTarget = 1.15;
        clampCameraTarget();
        saveState();
      };
      rankList.appendChild(el);
    });
  }

  function openModal(b) {
    selectedBook = b;
    document.getElementById("mTitle").textContent = b.title + (b.subtitle ? `：${b.subtitle}` : "");
    document.getElementById("mMeta").textContent = `${b.author} · ${b.format} · ${b.duration_text}（${b.sessions}次） · ${b.is_completed ? "已完结" : "未完结"}`;
    document.getElementById("mFrontImg").src = b.front_uri || "";
    document.getElementById("mSpineImg").src = b.spine_uri || "";
    document.getElementById("mBackImg").src = b.back_uri || "";
    document.getElementById("mNotes").textContent = b.notes || "暂无备注";
    const metaExtra = [
      `封面来源：${b.cover_source || "unknown"}`,
      b.publisher ? `出版社：${b.publisher}` : "",
      b.isbn ? `ISBN：${b.isbn}` : "",
      b.warnings && b.warnings.length ? `清洗提示：${b.warnings.join(" / ")}` : "",
    ].filter(Boolean).join(" · ");
    document.getElementById("mExtra").textContent = metaExtra;
    document.getElementById("mToggleDone").textContent = b.is_completed ? "标为未完结" : "标为已完结";
    document.getElementById("modalMask").classList.add("show");
  }

  document.getElementById("mClose").onclick = () => document.getElementById("modalMask").classList.remove("show");
  document.getElementById("mToggleDone").onclick = () => {
    if (!selectedBook) return;
    selectedBook.is_completed = !selectedBook.is_completed;
    renderRank();
    openModal(selectedBook);
    saveState();
  };

  document.getElementById("btnSpread").onclick = () => {
    books.forEach(b => { b.pose = "front"; applyBookPoseTarget(b, false); });
    saveState();
  };
  document.getElementById("btnShelf").onclick = () => {
    books.forEach(b => { b.pose = "shelf"; applyBookPoseTarget(b, false); });
    saveState();
  };
  document.getElementById("btnResetCam").onclick = resetCamera;
  document.getElementById("btnToggleRank").onclick = () => {
    sidebar.classList.toggle("hidden");
    stage.classList.toggle("wide");
    setTimeout(onResize, 270);
  };

  document.querySelectorAll(".pill").forEach(p => {
    p.onclick = () => {
      document.querySelectorAll(".pill").forEach(x => x.classList.remove("active"));
      p.classList.add("active");
      currentFilter = p.dataset.filter;
      renderRank();
    };
  });

  document.querySelectorAll(".seg-btn").forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll(".seg-btn").forEach(x => x.classList.remove("active"));
      btn.classList.add("active");
      layoutMode = btn.dataset.mode;
      rebuildShelf();
      resetCamera();
    };
  });

  function onResize() {
    const w = Math.max(1, stage.clientWidth);
    const h = Math.max(1, stage.clientHeight);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  }
  window.addEventListener("resize", onResize);

  // ===== Init & Render Loop =====
  rebuildShelf();
  books.forEach(b => applyBookPoseTarget(b, true));
  resetCamera();
  camCur.copy(camTarget);
  camDist = camDistTarget;
  onResize();
  renderRank();

  function animate() {
    requestAnimationFrame(animate);
    camCur.lerp(camTarget, 0.12);
    camDist += (camDistTarget - camDist) * 0.12;
    camera.position.set(camCur.x, camCur.y + 0.08, camDist);
    camera.lookAt(camCur.x, camCur.y, 0);

    books.forEach(b => {
      if (!b.mesh) return;
      b.mesh.position.lerp(b.targetPos, 0.14);
      b.mesh.rotation.y += (b.targetRotY - b.mesh.rotation.y) * 0.14;
    });

    renderer.render(scene, camera);
  }
  animate();
})();

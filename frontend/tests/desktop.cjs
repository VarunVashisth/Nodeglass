// Real Electron + FastAPI smoke test. Only the native folder dialog is substituted.
const { _electron: electron, expect } = require("@playwright/test");
const { resolve } = require("node:path");
const { mkdtemp, rm, writeFile } = require("node:fs/promises");
const { tmpdir } = require("node:os");

(async () => {
  const profile = await mkdtemp(resolve(tmpdir(), "nodeglass-desktop-"));
  let app, page, backendUrl;
  const rescanRepo = await mkdtemp(resolve(tmpdir(), "nodeglass-rescan-"));
  const failures = [];
  const missingResponses = [];
  let diagnostics = "";
  try {
    app = await electron.launch({
      executablePath: process.env.NODEGLASS_ELECTRON_EXECUTABLE,
      args: [".", "--user-data-dir=" + profile],
      cwd: resolve(__dirname, ".."),
      timeout: 40000,
    });
    app.process().stderr.on("data", (data) => {
      diagnostics = (diagnostics + String(data)).slice(-5000);
    });
    page = await app.firstWindow();
    await page.setViewportSize({ width: 1500, height: 1000 });
    backendUrl = await page.evaluate(
      async () => (await window.nodeglass.connection()).url,
    );
    page.on("console", (msg) => {
      if (["error", "warning"].includes(msg.type()))
        console.log("Renderer:", msg.text());
    });
    page.on("pageerror", (error) => failures.push(error.message));
    page.on("response", (response) => {
      if (response.status() === 404 && response.url().includes("/symbols/"))
        missingResponses.push(response.url());
    });
    await expect(
      page.getByRole("heading", { name: "Understand the connections." }),
    ).toBeVisible();
    await app.evaluate(
      ({ dialog }, folder) => {
        dialog.showOpenDialog = async () => ({
          canceled: false,
          filePaths: [folder],
        });
      },
      resolve(__dirname, "../../fixtures/example"),
    );
    await page
      .getByRole("button", { name: "Open repository", exact: true })
      .click();
    await expect(
      page.getByText("Analysis complete", { exact: true }),
    ).toBeVisible({ timeout: 20000 });
    await expect(page.locator(".react-flow__node")).toHaveCount(3);
    await expect(page.locator(".react-flow__edge")).toHaveCount(2);
    await page.getByRole("button", { name: "Call graph", exact: true }).click();
    await page
      .locator(".react-flow__node")
      .filter({ has: page.locator("strong", { hasText: /^login$/ }) })
      .click();
    await expect(page.locator(".inspection h2")).toHaveText("login");
    await expect(page.locator(".inspection")).toContainText(
      "username, password",
    );
    await page.getByLabel("Ownership", { exact: true }).uncheck();
    const downstreamResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/graph?") &&
        new URL(response.url()).searchParams.get("start") &&
        new URL(response.url()).searchParams.get("view") === "calls",
    );
    await page.getByRole("button", { name: "Downstream", exact: true }).click();
    const downstreamGraph = await (await downstreamResponse).json();
    await expect(page.locator(".react-flow__node")).toHaveCount(3);
    await expect(page.locator(".react-flow__edge")).toHaveCount(2);
    const conditionalEdge = downstreamGraph.edges.find(
      (edge) => edge.metadata.conditional,
    );
    expect(conditionalEdge).toBeTruthy();
    const conditionalPath = page.locator(
      `.react-flow__edge[data-id="${conditionalEdge.id}"] .react-flow__edge-interaction`,
    );
    await conditionalPath.hover();
    await expect(
      page.locator(`.react-flow__edge[data-id="${conditionalEdge.id}"]`),
    ).toContainText("conditional");
    await page.locator(".graph-caption").hover();
    await expect(page.locator(".react-flow__edge-text")).toHaveCount(0);
    const flowResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/graph?") &&
        new URL(response.url()).searchParams.get("view") === "flow",
    );
    // Enter through the tab, where selection previously doubled as the flow target.
    await page
      .getByRole("button", { name: "Function flow", exact: true })
      .click();
    const originalFlow = await (await flowResponse).json();
    const flowRequests = [];
    page.on("request", (request) => {
      if (
        request.url().includes("/graph?") &&
        new URL(request.url()).searchParams.get("view") === "flow"
      )
        flowRequests.push(request.url());
    });
    const nodeIds = () =>
      page
        .locator(".react-flow__node")
        .evaluateAll((nodes) =>
          nodes.map((n) => n.getAttribute("data-id")).sort(),
        );
    await expect(page.locator(".react-flow__node")).toHaveCount(
      originalFlow.nodes.length,
    );
    const originalIds = await nodeIds();
    for (const kind of ["condition", "return", "call"]) {
      const internal = originalFlow.nodes.find(
        (node) => node.metadata.flow_kind === kind,
      );
      expect(internal).toBeTruthy();
      await page.locator(`.react-flow__node[data-id="${internal.id}"]`).click();
      await expect(page.locator(".inspection .type-tag")).toHaveText(kind);
      await expect(page.locator(".inspection")).toContainText("SOURCE PREVIEW");
      await expect(
        page.getByRole("button", { name: "View function flow", exact: true }),
      ).toHaveCount(0);
      // Re-selecting the tab must not turn the selected statement into a function.
      await page
        .getByRole("button", { name: "Function flow", exact: true })
        .click();
      expect(await nodeIds()).toEqual(originalIds);
      expect(flowRequests).toEqual([]);
    }
    await page.getByRole("button", { name: "Clear selection" }).click();
    expect(await nodeIds()).toEqual(originalIds);
    expect(flowRequests).toEqual([]);
    const callBlock = originalFlow.nodes.find(
      (node) =>
        node.type === "flow_call" &&
        node.metadata.calls.some((call) => call.name === "get_user"),
    );
    expect(callBlock).toBeTruthy();
    await page.locator(`.react-flow__node[data-id="${callBlock.id}"]`).click();
    expect(flowRequests).toEqual([]);
    await page
      .getByRole("button", { name: "Open get_user flow", exact: true })
      .click();
    await expect.poll(() => flowRequests.length).toBe(1);
    expect(new URL(flowRequests[0]).searchParams.get("start")).toBe(
      callBlock.metadata.calls[0].target_id,
    );
    await expect(page.locator(".flow_entry strong")).toHaveText("get_user");
    await page.getByRole("button", { name: "Call graph", exact: true }).click();
    await page
      .locator(".react-flow__node")
      .filter({ has: page.locator("strong", { hasText: /^login$/ }) })
      .click();
    await page
      .getByRole("button", { name: "View function flow", exact: true })
      .click();
    await expect(page.locator(".flow_condition")).toHaveCount(1);
    await expect(page.locator(".react-flow__node")).not.toHaveCount(0);
    const baseCount = await page.locator(".react-flow__node").count();
    await page.getByLabel("Data dependencies", { exact: true }).check();
    await expect
      .poll(() => page.locator(".react-flow__edge").count())
      .toBeGreaterThan(originalFlow.edges.length);
    await expect(page.locator(".react-flow__node")).toHaveCount(baseCount);
    await page.getByLabel("Call relationships", { exact: true }).check();
    await expect
      .poll(() => page.locator(".react-flow__node").count())
      .toBeGreaterThan(baseCount);
    await page.getByLabel("Data dependencies", { exact: true }).uncheck();
    await page.getByLabel("Call relationships", { exact: true }).uncheck();
    await expect(page.locator(".react-flow__node")).toHaveCount(baseCount);
    await page.getByRole("button", { name: "Clear selection" }).click();
    await page.screenshot({
      path: resolve(__dirname, "../test-results/function-flow.png"),
    });
    await page.getByRole("button", { name: "Scan", exact: true }).click();
    await expect(
      page.getByText("Analysis complete", { exact: true }),
    ).toBeVisible({ timeout: 20000 });
    // A second repository exercises generic nested branches, loop backs and finalizers.
    await app.evaluate(
      ({ dialog }, folder) => {
        dialog.showOpenDialog = async () => ({
          canceled: false,
          filePaths: [folder],
        });
      },
      resolve(__dirname, "../../fixtures/flow_demo"),
    );
    await page
      .getByRole("button", { name: "Open folder", exact: true })
      .click();
    await expect(
      page.getByText("Analysis complete", { exact: true }),
    ).toBeVisible({ timeout: 20000 });
    await page.getByRole("button", { name: "Call graph", exact: true }).click();
    await page
      .locator(".react-flow__node")
      .filter({ has: page.locator("strong", { hasText: /^summarize$/ }) })
      .click();
    await page
      .getByRole("button", { name: "View function flow", exact: true })
      .click();
    await expect(page.locator(".flow_loop")).toHaveCount(1);
    await expect
      .poll(() => page.locator(".flow_exception").count())
      .toBeGreaterThan(0);
    await expect
      .poll(() => page.locator(".flow_operation").count())
      .toBeGreaterThan(0);
    await page.locator(".flow_operation").first().click();
    await expect(page.locator(".flow-inspection .type-tag")).toHaveText(
      "operation",
    );
    await expect(page.locator(".flow-inspection")).toContainText("total = 0");
    await page
      .getByRole("button", { name: "Clear selection", exact: true })
      .click();
    await page.getByRole("button", { name: "Fit graph", exact: true }).click();
    await page.screenshot({
      path: resolve(__dirname, "../test-results/function-flow-complex.png"),
    });
    // User's chat.py: lexical ownership is explicit, external sites are compact,
    // and the source fixture is never imported or executed.
    await app.evaluate(
      ({ dialog }, folder) => {
        dialog.showOpenDialog = async () => ({
          canceled: false,
          filePaths: [folder],
        });
      },
      resolve(__dirname, "../../fixtures/chat_example"),
    );
    await page
      .getByRole("button", { name: "Open folder", exact: true })
      .click();
    await expect(
      page.getByText("Analysis complete", { exact: true }),
    ).toBeVisible({ timeout: 20000 });
    await page.getByRole("button", { name: "Call graph", exact: true }).click();
    const ownershipResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/graph?") &&
        new URL(response.url()).searchParams.get("include_ownership") ===
          "true" &&
        new URL(response.url()).searchParams.get("view") === "calls",
    );
    await page.getByLabel("Ownership", { exact: true }).check();
    const chatGraph = await (await ownershipResponse).json();
    const functionIds = chatGraph.nodes
      .filter((node) => node.type === "function")
      .map((node) => node.id);
    expect(functionIds).toHaveLength(4);
    expect(
      chatGraph.edges
        .filter((edge) => edge.type === "DEFINES")
        .map((edge) => edge.target)
        .sort(),
    ).toEqual([...functionIds].sort());
    await expect(page.locator(".module_execution")).toHaveCount(1);
    await expect(page.locator(".react-flow__node")).toHaveCount(
      chatGraph.nodes.length,
    );
    await page.getByRole("button", { name: "Fit graph", exact: true }).click();
    const positions = () =>
      page
        .locator(".react-flow__node")
        .evaluateAll((nodes) =>
          Object.fromEntries(
            nodes.map((node) => [
              node.getAttribute("data-id"),
              node.style.transform,
            ]),
          ),
        );
    const rectangles = await page.locator(".code-node").evaluateAll((nodes) =>
      nodes.map((node) => {
        const box = node.getBoundingClientRect();
        return {
          left: box.left,
          right: box.right,
          top: box.top,
          bottom: box.bottom,
          label: node.textContent,
        };
      }),
    );
    for (let i = 0; i < rectangles.length; i++)
      for (let j = i + 1; j < rectangles.length; j++) {
        const a = rectangles[i],
          b = rectangles[j];
        const overlap =
          Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
          Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
        expect(overlap, `Node overlap: ${a.label} / ${b.label}`).toBe(false);
      }
    const beforeSelection = await positions();
    const dynamicGroup = chatGraph.nodes.find(
      (node) => node.type === "dynamic_call",
    );
    await page
      .locator(`.react-flow__node[data-id="${dynamicGroup.id}"]`)
      .click();
    await expect(page.locator(".inspection .relation-row")).toHaveCount(
      dynamicGroup.metadata.site_count,
    );
    await expect(page.locator(".inspection")).toContainText("SOURCE PREVIEW");
    await expect(
      page.getByRole("button", { name: "View function flow", exact: true }),
    ).toHaveCount(0);
    expect(await positions()).toEqual(beforeSelection);
    await page.locator(".inspection .relation-row").last().click();
    await expect(page.locator(".source-preview")).toBeVisible();
    await page
      .getByRole("button", { name: "Clear selection", exact: true })
      .click();
    await page.screenshot({
      path: resolve(__dirname, "../test-results/chat-call-graph.png"),
    });
    await page.getByLabel("Expand call sites", { exact: true }).check();
    await expect
      .poll(() => page.locator(".react-flow__node").count())
      .toBeGreaterThan(chatGraph.nodes.length);
    await page.getByLabel("Expand call sites", { exact: true }).uncheck();
    await expect(page.locator(".react-flow__node")).toHaveCount(
      chatGraph.nodes.length,
    );
    await page
      .locator(".react-flow__node")
      .filter({
        has: page.locator("strong", { hasText: /^_safe_json_loads_llm$/ }),
      })
      .click();
    await page
      .getByRole("button", { name: "View function flow", exact: true })
      .click();
    await expect(page.locator(".flow_condition")).toHaveCount(3);
    await expect(
      page
        .locator(".flow_exception")
        .filter({ hasText: "Except json.JSONDecodeError" }),
    ).toHaveCount(1);
    await page.getByRole("button", { name: "Fit graph", exact: true }).click();
    await page.screenshot({
      path: resolve(__dirname, "../test-results/chat-function-flow.png"),
    });
    // Reproduce the stale-ID failure with an unchanged group ID but moved calls.
    const sourcePath = resolve(rescanRepo, "worker.py");
    let source =
      'def worker():\n    print("first")\n    print("second")\n    return 1\n';
    await writeFile(sourcePath, source);
    await app.evaluate(({ dialog }, folder) => {
      dialog.showOpenDialog = async () => ({
        canceled: false,
        filePaths: [folder],
      });
    }, rescanRepo);
    await page
      .getByRole("button", { name: "Open folder", exact: true })
      .click();
    await expect(
      page.getByText("Analysis complete", { exact: true }),
    ).toBeVisible({ timeout: 20000 });
    const initialGraphResponse = page.waitForResponse(
      (response) =>
        response.url().includes("/graph?") &&
        new URL(response.url()).searchParams.get("view") === "calls",
    );
    await page.getByRole("button", { name: "Call graph", exact: true }).click();
    const initialResponse = await initialGraphResponse;
    const initialGraph = await initialResponse.json();
    const group = initialGraph.nodes.find(
      (node) => node.metadata.call_sites?.length === 2,
    );
    expect(group).toBeTruthy();
    await page.locator(`.react-flow__node[data-id="${group.id}"]`).click();
    await page.locator(".inspection .relation-row").last().click();
    await expect(page.locator(".inspection .source-preview")).toContainText(
      "return 1",
    );
    const projectBase = new URL(initialResponse.url()).pathname.split(
      "/graph",
    )[0];
    // Return already-completed scans to exercise a missed 'running' status transition.
    await page.route(`**${projectBase}/scan`, async (route) => {
      const response = await route.fetch();
      let state = await response.json();
      for (let i = 0; i < 200 && state.status === "running"; i++) {
        const progress = await page.request.get(
          backendUrl + projectBase + "/status",
          { headers: route.request().headers() },
        );
        state = await progress.json();
        if (state.status === "running")
          await new Promise((resolve) => setTimeout(resolve, 10));
      }
      expect(state.status).toBe("complete");
      await route.fulfill({ response, json: state });
    });
    const missingDetails = [];
    const requestedDetails = [];
    page.on("response", (response) => {
      if (
        response.url().includes(projectBase + "/symbols/") &&
        response.status() === 404
      )
        missingDetails.push(response.url());
    });
    page.on("request", (request) => {
      if (request.url().includes(projectBase + "/symbols/"))
        requestedDetails.push(request.url().split("/symbols/")[1]);
    });
    async function rescanAndReadGraph() {
      const updated = page.waitForResponse(
        (response) =>
          response.url().includes(projectBase + "/graph?") &&
          new URL(response.url()).searchParams.get("view") === "calls",
      );
      await page.getByRole("button", { name: "Scan", exact: true }).click();
      return (await updated).json();
    }
    source = source.replace(
      '    print("first")',
      '    marker = 0\n    print("first")',
    );
    await writeFile(sourcePath, source);
    requestedDetails.length = 0;
    const moved = await rescanAndReadGraph();
    const movedGroup = moved.nodes.find((node) => node.id === group.id);
    expect(movedGroup).toBeTruthy();
    expect(movedGroup.metadata.call_sites.map((site) => site.id)).not.toEqual(
      group.metadata.call_sites.map((site) => site.id),
    );
    await expect(page.locator(".inspection .source-preview")).toContainText(
      'print("first")',
    );
    expect(
      requestedDetails.some((id) =>
        group.metadata.call_sites.some((site) => site.id === id),
      ),
    ).toBe(false);
    await page.locator(".inspection .relation-row").last().click();
    await expect(page.locator(".inspection .source-preview")).toContainText(
      "return 1",
    );
    const stableSite = movedGroup.metadata.call_sites.at(-1).id;
    source = source.replace("return 1", "return 2");
    await writeFile(sourcePath, source);
    const unchangedIds = await rescanAndReadGraph();
    expect(
      unchangedIds.nodes
        .find((node) => node.id === group.id)
        .metadata.call_sites.at(-1).id,
    ).toBe(stableSite);
    await expect(page.locator(".inspection .source-preview")).toContainText(
      "return 2",
    );
    await expect(
      page.locator(".inspection .relation-row.active-row"),
    ).toContainText("worker.py:4");
    // Removing a group clears its selection; deleting a definition does likewise.
    await writeFile(sourcePath, "def worker():\n    return 2\n");
    await rescanAndReadGraph();
    await expect(page.locator(".inspection")).toHaveCount(0);
    await page
      .locator(".react-flow__node")
      .filter({ has: page.locator("strong", { hasText: /^worker$/ }) })
      .click();
    await expect(page.locator(".inspection h2")).toHaveText("worker");
    await writeFile(sourcePath, "def replacement():\n    return 3\n");
    await rescanAndReadGraph();
    await expect(page.locator(".inspection")).toHaveCount(0);
    await expect(page.locator(".error-banner")).toHaveCount(0);
    expect(missingDetails).toEqual([]);
    expect(missingResponses).toEqual([]);
    expect(failures).toEqual([]);
    console.log(
      "PASS: Electron folder workflow, real backend scan, dependency/call/flow rendering, conditional edges, inspector, rescan.",
    );
  } catch (error) {
    console.error(
      "Desktop test failure:",
      error,
      diagnostics,
      "Missing detail responses:",
      missingResponses,
    );
    if (page && !page.isClosed()) {
      console.log(await page.locator("body").innerText());
      await page.screenshot({
        path: resolve(__dirname, "../test-results/failure.png"),
      });
    }
    throw error;
  } finally {
    if (app) await app.close();
    if (backendUrl)
      await expect
        .poll(
          async () => {
            try {
              await fetch(backendUrl + "/health", {
                signal: AbortSignal.timeout(1000),
              });
              return false;
            } catch {
              return true;
            }
          },
          { timeout: 5000 },
        )
        .toBe(true);
    await rm(profile, { recursive: true, force: true });
    await rm(rescanRepo, { recursive: true, force: true });
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

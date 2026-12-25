// Run against a local readiness Studio. All writes are intercepted in the browser.
const assert = require("node:assert/strict");
const {chromium} = require("playwright");
const {case_ids: ids} = require("../../datasets/partitions/readiness-review-queue-v0.2.0.json");

async function checkPilot(page) {
    const base = "http://127.0.0.1:" + (process.env.STUDIO_TEST_PORT || "8765");
    const saved = new Set();
    await page.route("**/api/**", async route => {
        const request = route.request();
        const url = new URL(request.url());
        if (request.method() !== "GET") {
            if (url.pathname !== "/api/events" || url.searchParams.get("scope") !== "pilot") {
                return route.abort();
            }
            const id = request.postDataJSON().subject;
            assert.ok(ids.includes(id));
            saved.add(id);
            return route.fulfill({status: 201, json: {}});
        }
        if (url.pathname !== "/api/progress" && url.pathname !== "/api/cases") {
            return route.continue();
        }
        assert.equal(url.searchParams.get("scope"), "pilot");
        const response = await route.fetch();
        const data = await response.json();
        if (data.rows) {
            for (const row of data.rows) {
                assert.ok(ids.includes(row.case_id));
                row.status = saved.has(row.case_id) ? "reviewed" : "candidate";
            }
        } else {
            data.status = {candidate: 20 - saved.size, reviewed: saved.size};
            data.resume = null;
        }
        return route.fulfill({response, json: data});
    });
    await page.addInitScript(() => {
        localStorage.setItem("phase3b.reviewer", "fixture");
        localStorage.setItem("phase3b.cursor.0.2.0.readiness.pilot.fixture", "agent_routing-001-pt-BR");
    });
    const visible = id => page.locator("#active-case").filter({hasText: id}).waitFor();
    await page.goto(base + "/?scope=pilot");
    await visible(ids[0]);
    assert.equal(await page.locator("#scope").inputValue(), "pilot");
    assert.equal(await page.locator("#progress-scenarios li").count(), 4);
    assert.deepEqual((await page.locator("#case-list button").allTextContents())
        .map(text => text.split(" · ")[0]), ids);
    await page.click("#next");
    await visible(ids[1]);
    await page.click("#previous");
    await visible(ids[0]);
    await page.selectOption("[name=language]", "en-US");
    await page.waitForSelector("#case-list button");
    await page.click("#resume");
    await visible(ids.find(id => id.endsWith("en-US")));
    await page.selectOption("[name=language]", "");
    await page.waitForSelector("#case-list button:nth-child(1)");
    await page.locator("#case-list button").first().click();
    await visible(ids[0]);

    async function simulateSave() {
        await page.locator("[name=canonical]").first().check();
        await page.selectOption("#risk", "insufficient_evidence");
        await page.fill("#risk-rationale", "The fixture lacks evidence of impact.");
        await page.locator("[name=evidence]").first().check();
        await page.fill("#rationale", "Browser test fixture");
        await page.check("#attest");
        await page.click("#annotation button[type=submit]");
    }
    await simulateSave();
    await visible(ids[1]);
    assert.ok(saved.has(ids[0]));
    for (const id of ids.slice(2)) saved.add(id);
    await simulateSave();
    await page.locator("#queue-progress").filter({hasText: "20/20 Queue complete"}).waitFor();
    assert.equal(await page.locator("#scope").inputValue(), "pilot");
    assert.equal(await page.locator("#pending").isDisabled(), true);
    await visible(ids[1]);
}

(async () => {
    const browser = await chromium.launch({channel: "chrome"});
    try {
        const page = await browser.newPage({serviceWorkers: "block"});
        page.setDefaultTimeout(5000);
        await checkPilot(page);
        console.log("Pilot navigation, scoped resume, simulated save and completion passed.");
    } finally {
        await browser.close();
    }
})();

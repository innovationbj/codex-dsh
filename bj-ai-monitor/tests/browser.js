async page => {
  const check = (condition, msg) => { if (!condition) throw new Error(msg); };
  const text = id => page.locator(id).innerText();
  const click = id => page.locator(id).click({timeout:4000});
  const select = (id, value) => page.locator(id).selectOption(value);
  const reload = async () => {
    await Promise.all([page.waitForResponse(r => r.url().endsWith("/api/usage")), page.reload()]);
    await page.locator("#content").waitFor({state:"visible",timeout:4000});
  };
  await reload();
  check(await page.locator("#demo").isVisible(), "requires demo mode");
  check(await text("#total") === "¥3.95" && await text("#today") === "¥0.36", "demo totals");
  check(await text("#count") === "22", "week count");
  const month = await text("#monthly");
  await click("#next");
  check((await text("#pages")).startsWith("2 /"), "pagination");
  await click("#prev");
  await click('[data-days="30"]');
  check(await page.locator(".col").count() === 30, "30-day plot");
  await click('[data-days="month"]');
  check(await text("#total") === month, "month chart");
  await click('[data-days="7"]');
  await select("#project","Atlas");
  await select("#purpose","test");
  check(await text("#monthly") === month && await text("#total") === "¥3.95", "filters do not alter totals");
  await click("#rows tr:first-child button");
  check((await text(".detail")).includes("批量处理"), "details");
  await select("#kind","pending");
  check(await page.locator("#empty").isVisible(), "empty filter");
  for (const id of ["#kind","#project","#purpose"]) await select(id,"");
  await click("#config");
  check((await text("dialog")).includes("模拟数据"), "settings");
  await page.keyboard.press("Escape");
  await click("#theme");
  const current = await page.locator("html").getAttribute("class");
  await reload();
  check((await page.locator("html").getAttribute("class") || "") === (current || ""), "theme retention");
  await click("#theme");
  for (const width of [390,320,768,1024,1440]) {
    await page.setViewportSize({width,height:900});
    await click('[data-days="30"]');
    await click("#rows tr:first-child button");
    check(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth), "overflow at "+width);
  }
  await page.route("**/api/usage",async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.records = [data.records[0]];
    Object.assign(data.records[0],{project:"<i>raw</i>", cny:null});
    data.quota.sample=null;
    data.quota.valid=false;
    await route.fulfill({json:data});
  });
  await reload();
  check(await text("#monthly")==="待核" && await text("#five strong")==="—", "unknown cost and quota");
  check((await text("#rows")).includes("<i>raw</i>") && await page.locator("#rows i").count()===0, "plain text");
  await page.unroute("**/api/usage");
  await reload();
  return "OK: totals, paging, filters, details, settings, theme, 5 widths, missing data";
}

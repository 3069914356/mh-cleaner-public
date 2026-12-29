import fs from "node:fs/promises";
import { SpreadsheetFile, Workbook } from "file:///C:/Users/Administrator/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs";

const projectRoot = "E:/开发者/梦幻西游/梦幻西游资料清洗器";
const outputDir = `${projectRoot}/templates`;
const previewDir = `${projectRoot}/artifacts/v91/operations_template_preview`;
const fileName = "梦幻账号成长投资助手_经营数据导入模板.xlsx";
await fs.mkdir(outputDir, { recursive: true });
await fs.mkdir(previewDir, { recursive: true });

const workbook = Workbook.create();
const input = workbook.worksheets.add("经营数据导入");
const guide = workbook.worksheets.add("填写说明");
const values = workbook.worksheets.add("选项值");

const navy = "#17365D";
const blue = "#D9EAF7";
const pale = "#F6F8FB";
const green = "#E2F0D9";
const amber = "#FFF2CC";
const red = "#FCE4D6";
const border = "#B8C4D0";

input.showGridLines = false;
input.mergeCells("A1:O1");
input.getRange("A1:O1").values = [["梦幻账号成长投资助手 · 真实经营数据导入模板（V9.1）"]];
input.getRange("A1:O1").format = {
  fill: navy,
  font: { bold: true, color: "#FFFFFF", size: 16 },
  horizontalAlignment: "center",
  verticalAlignment: "center",
};
input.getRange("A1:O1").format.rowHeight = 32;
input.mergeCells("A2:O2");
input.getRange("A2:O2").values = [["黄色列由系统计算；空值不会当作0；物品折算收入必须填写价格来源；只有“是否确认=是”的记录才进入正式经营分析。"]];
input.getRange("A2:O2").format = {
  fill: amber,
  font: { color: "#7F6000", italic: true },
  wrapText: true,
  verticalAlignment: "center",
};
input.getRange("A2:O2").format.rowHeight = 34;

const headers = [
  "日期", "五开组合ID", "活动名称", "游戏币收入（万）", "物品折算收入（万）",
  "游戏币投入（万）", "点卡或时间成本（万）", "资源消耗（万）", "实际用时（分钟）",
  "净收益（万）", "单位时间收益（万/小时）", "价格来源", "数据来源", "是否确认", "备注",
];
input.getRange("A4:O4").values = [headers];
input.getRange("A4:O4").format = {
  fill: navy,
  font: { bold: true, color: "#FFFFFF" },
  horizontalAlignment: "center",
  verticalAlignment: "center",
  wrapText: true,
  borders: { preset: "outside", style: "medium", color: navy },
};
input.getRange("A4:O4").format.rowHeight = 36;
input.getRange("A5:O204").format = {
  fill: "#FFFFFF",
  borders: { preset: "inside", style: "thin", color: border },
  verticalAlignment: "center",
};
input.getRange("J5:K204").format.fill = amber;
input.getRange("A5:A204").format.numberFormat = "yyyy-mm-dd";
input.getRange("D5:H204").format.numberFormat = "0.00";
input.getRange("I5:I204").format.numberFormat = "0";
input.getRange("J5:K204").format.numberFormat = "0.00";
input.getRange("J5").formulas = [["=IF(COUNTA(D5:H5)=5,D5+E5-F5-G5-H5,\"\")"]];
input.getRange("J5:J204").fillDown();
input.getRange("K5").formulas = [["=IF(AND(J5<>\"\",I5>0),J5*60/I5,\"\")"]];
input.getRange("K5:K204").fillDown();
input.getRange("A5:O6").values = [
  [new Date("2026-08-18T00:00:00Z"), 1, "抓鬼", 120, 50, 10, 20, 5, 120, null, null, "用户当天成交记录", "手工统计", "是", "示例行，可删除"],
  [null, null, null, null, null, null, null, null, null, null, null, null, null, "否", null],
];
input.getRange("J5:J204").formulas = Array.from({ length: 200 }, (_, index) => {
  const row = index + 5;
  return [`=IF(COUNTA(D${row}:H${row})=5,D${row}+E${row}-F${row}-G${row}-H${row},\"\")`];
});
input.getRange("K5:K204").formulas = Array.from({ length: 200 }, (_, index) => {
  const row = index + 5;
  return [`=IF(AND(J${row}<>\"\",I${row}>0),J${row}*60/I${row},\"\")`];
});
input.getRange("N5:N204").dataValidation = { rule: { type: "list", values: ["是", "否"] } };
input.getRange("B5:B204").dataValidation = { rule: { type: "whole", operator: "between", formula1: 1, formula2: 999999 } };
input.getRange("D5:I204").dataValidation = { rule: { type: "decimal", operator: "greaterThanOrEqual", formula1: 0 } };
input.getRange("E5:E204").conditionalFormats.addCustom("=AND($E5<>\"\",$L5=\"\")", { fill: red, font: { color: "#9C0006" } });
input.getRange("N5:N204").conditionalFormats.add("containsText", { text: "是", format: { fill: green, font: { color: "#375623" } } });
input.freezePanes.freezeRows(4);
input.getRange("A:O").format.font = { name: "Microsoft YaHei UI", size: 10 };
const widths = [13, 12, 20, 16, 18, 16, 20, 16, 16, 15, 22, 24, 22, 12, 30];
widths.forEach((width, index) => { input.getRangeByIndexes(0, index, 204, 1).format.columnWidth = width; });

guide.showGridLines = false;
guide.mergeCells("A1:D1");
guide.getRange("A1:D1").values = [["经营数据模板填写说明"]];
guide.getRange("A1:D1").format = { fill: navy, font: { bold: true, color: "#FFFFFF", size: 16 }, horizontalAlignment: "center" };
guide.getRange("A3:D3").values = [["字段", "是否必填", "填写规则", "错误保护"]];
guide.getRange("A3:D3").format = { fill: navy, font: { bold: true, color: "#FFFFFF" }, horizontalAlignment: "center" };
const guideRows = [
  ["日期", "是", "YYYY-MM-DD", "日期格式不对时整行不导入"],
  ["五开组合ID", "是", "填写助手中的组合ID", "不能猜测或自动创建组合"],
  ["游戏币/物品/成本", "至少一项", "数字≥0；留空表示未知", "空值不会按0计算"],
  ["物品折算收入", "否", "有可信价格来源时填写", "缺价格来源时自动保持为空"],
  ["实际用时", "否", "分钟，数字≥0", "未知时单位时间收益为空"],
  ["是否确认", "是", "是/否", "未确认数据不进入正式利润"],
  ["修改与删除", "—", "在助手经营数据历史中操作", "只追加修订/作废事件，不物理删除历史"],
];
guide.getRange(`A4:D${3 + guideRows.length}`).values = guideRows;
guide.getRange(`A3:D${3 + guideRows.length}`).format.borders = { preset: "all", style: "thin", color: border };
guide.getRange(`A4:D${3 + guideRows.length}`).format.wrapText = true;
guide.getRange("A:D").format.font = { name: "Microsoft YaHei UI", size: 10 };
guide.getRange("A:A").format.columnWidth = 22;
guide.getRange("B:B").format.columnWidth = 13;
guide.getRange("C:C").format.columnWidth = 38;
guide.getRange("D:D").format.columnWidth = 42;
guide.freezePanes.freezeRows(3);

values.showGridLines = false;
values.getRange("A1:B1").values = [["选项", "值"]];
values.getRange("A1:B1").format = { fill: navy, font: { bold: true, color: "#FFFFFF" } };
values.getRange("A2:B3").values = [["是否确认", "是"], ["是否确认", "否"]];
values.getRange("A1:B3").format.borders = { preset: "all", style: "thin", color: border };
values.getRange("A:B").format.columnWidth = 20;

const inspect = await workbook.inspect({ kind: "sheet,formula", maxChars: 5000, tableMaxRows: 8, tableMaxCols: 15 });
await fs.writeFile(`${previewDir}/inspect.txt`, inspect.ndjson ?? String(inspect), "utf8");
for (const sheetName of ["经营数据导入", "填写说明", "选项值"]) {
  const preview = await workbook.render({ sheetName, autoCrop: "all", scale: 1, format: "png" });
  await fs.writeFile(`${previewDir}/${sheetName}.png`, new Uint8Array(await preview.arrayBuffer()));
}
const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(`${outputDir}/${fileName}`);
await fs.copyFile(`${outputDir}/${fileName}`, `C:/Users/Administrator/Desktop/${fileName}`);
console.log(JSON.stringify({ output: `${outputDir}/${fileName}`, desktop: `C:/Users/Administrator/Desktop/${fileName}` }, null, 2));

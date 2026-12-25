import { translate as tr, useLocale } from "@testos/i18n";
import { Home, Blocks, Sparkles, ListChecks, Layers, Image, Cpu, Plug, Server, Settings, ShieldCheck, Users, Activity } from "lucide-react";
export const osApps = [
    { id: "new", get title(){return tr("新建测试")}, get short(){return tr("新建测试")}, get description(){return tr("UI 自动巡检")}, href: "/new-test", Icon: Sparkles },
    { id: "execution", get title(){return tr("执行中心")}, get short(){return tr("执行中心")}, get description(){return tr("运行记录")}, href: "/execution", Icon: Activity },
    { id: "issues", get title(){return tr("问题中心")}, get short(){return tr("问题中心")}, get description(){return tr("需要复核的运行")}, href: "/issues", Icon: ShieldCheck },
    { id: "home", get title() {
            return tr("系统主页");
        }, get short() {
            return tr("首页");
        }, get description() {
            return tr("启动与恢复工作");
        }, href: "/console", Icon: Home },
    { id: "ai", get title() {
            return tr("AI 测试");
        }, get short() {
            return tr("AI 任务");
        }, get description() {
            return tr("目标、计划与执行");
        }, href: "/ai-tests", Icon: ListChecks },
    { id: "assets", get title() {
            return tr("测试资产");
        }, get short() {
            return tr("资产");
        }, get description() {
            return tr("需求、用例与数据");
        }, href: "/test-design", Icon: Layers },
    { id: "evidence", get title() {
            return tr("证据中心");
        }, get short() {
            return tr("证据");
        }, get description() {
            return tr("运行记录与报告");
        }, href: "/runs", Icon: Image },
    { id: "drivers", get title() {
            return tr("驱动中心");
        }, get short() {
            return tr("驱动");
        }, get description() {
            return tr("测试工具与版本");
        }, href: "/drivers", Icon: Cpu, admin: true },
    { id: "extensions", get title() {
            return tr("扩展中心");
        }, get short() {
            return tr("扩展中心");
        }, get description() {
            return tr("管理扩展包和工作流模板");
        }, href: "/extensions", Icon: Blocks },
    { id: "nodes", get title() {
            return tr("执行节点");
        }, get short() {
            return tr("节点");
        }, get description() {
            return tr("机器与资源");
        }, href: "/execution-nodes", Icon: Server, admin: true },
    { id: "settings", get title() {
            return tr("AI 设置");
        }, get short() {
            return tr("设置");
        }, get description() {
            return tr("模型与测试授权");
        }, href: "/ai-settings", Icon: Settings, admin: true },
    { id: "scenarios", get title() {
            return tr("固定测试");
        }, get short() {
            return tr("场景");
        }, get description() {
            return tr("管理可重复执行的场景");
        }, href: "/scenarios", Icon: Layers },
    { id: "spaces", get title() {
            return tr("工作空间");
        }, get short() {
            return tr("空间");
        }, get description() {
            return tr("切换团队测试空间");
        }, href: "/workspaces", Icon: Users },
    { id: "regressions", get title() {
            return tr("回归与版本对比");
        }, get short() {
            return tr("回归");
        }, get description() {
            return tr("规则、缺陷与版本证据");
        }, href: "/regressions", Icon: Activity },
    { id: "integrations", get title() {
            return tr("CI 与 Agent 接入");
        }, get short() {
            return tr("接入");
        }, get description() {
            return tr("流水线与外部智能体");
        }, href: "/integrations", Icon: Plug },
    { id: "approval", get title() {
            return tr("人工审批");
        }, get short() {
            return tr("审批");
        }, get description() {
            return tr("待处理的执行授权");
        }, href: "/approvals", Icon: ShieldCheck },
    { id: "access", get title() {
            return tr("身份与权限");
        }, get short() {
            return tr("成员");
        }, get description() {
            return tr("空间成员与权限");
        }, href: "/access", Icon: Users, admin: true },
    { id: "audit", get title() {
            return tr("审计记录");
        }, get short() {
            return tr("审计");
        }, get description() {
            return tr("追溯系统操作");
        }, href: "/audit", Icon: Activity },
];

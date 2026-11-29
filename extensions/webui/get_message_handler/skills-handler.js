import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerSkillsHandler(extData) {
  if (extData?.type === "skills_tool" || extData?.tool_name === "skills_tool") {
    extData.handler = (log) => {
      const displayKvps = { ...log.kvps };
      delete displayKvps._tool_name;
      let content = log.content;
      if (displayKvps.action === "load" && /^Skill: /.test(content)) {
        content = content.match(/^Description:[ \t]*(?:\r?\n)?([^\r\n]+)/m)?.[1] || "";
        delete displayKvps.skill_name;
      }
      if (["search", "list"].includes(displayKvps.action) && content) {
        const count = content.split("\n", 1)[0].match(/\((\d+)\):$/)?.[1];
        if (count !== undefined) {
          const matches = content.split("\n").filter(line => line.startsWith("- ")).slice(0, 3);
          content = [count + (count === "1" ? " skill found" : " skills found"), ...matches].join("\n");
        }
      }
      return drawMessageToolSimple({ ...log, code: "SKL", displayKvps }, content);
    };
  }
}

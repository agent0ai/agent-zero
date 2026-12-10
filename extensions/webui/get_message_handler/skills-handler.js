import { drawMessageToolSimple } from "/js/messages.js";

export default async function registerSkillsHandler(extData) {
  if (extData?.type === "skills_tool" || extData?.tool_name === "skills_tool") {
    extData.handler = (log) => {
      const displayKvps = { ...log.kvps };
      delete displayKvps._tool_name;
      let content = String(log.content ?? "");
      if (content.startsWith("Skill: ")) {
        const metadata = content.split("\nContent (SKILL.md body):", 1)[0];
        content = metadata.match(/^Description:[ \t]*(?:\r?\n)?([^\r\n]+)/m)?.[1].trim() || "";
        if (log.heading?.startsWith("icon://school Loading skill:")) delete displayKvps.skill_name;
      } else if (content.startsWith("Skill file: ")) {
        content = displayKvps.file_path ? "" : content.split("\n", 1)[0].trimEnd();
      } else {
        const count = content.split("\n", 1)[0].match(/^(?:Available skills|Skills matching .+) \((\d+)\):\r?$/)?.[1];
        if (count !== undefined) {
          const matches = content.split("\n").filter(line => line.startsWith("- ")).slice(0, 3);
          content = [count + (count === "1" ? " skill found" : " skills found"), ...matches].join("\n");
        }
      }
      return drawMessageToolSimple({ ...log, code: "SKL", displayKvps }, content);
    };
  }
}

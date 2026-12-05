"use client";
import { useParams } from "next/navigation";
import Shell from "../../../lib/Shell";
import ModuleWorkspace from "../../../lib/ModuleWorkspace";

export default function ModulePage() {
  const p = useParams<{ module: string }>();
  return <Shell>{(lang) => <ModuleWorkspace moduleKey={p.module} lang={lang} />}</Shell>;
}

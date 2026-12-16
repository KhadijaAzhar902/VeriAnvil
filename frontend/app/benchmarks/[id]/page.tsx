import { demoParams } from "@/lib/demo-params";
import View from "./View";

export const generateStaticParams = () => demoParams("benchmarks");

export default function Page() {
  return <View />;
}

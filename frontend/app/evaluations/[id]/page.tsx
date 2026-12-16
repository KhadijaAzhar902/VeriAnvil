import { demoParams } from "@/lib/demo-params";
import View from "./View";

export const generateStaticParams = () => demoParams("evaluations");

export default function Page() {
  return <View />;
}

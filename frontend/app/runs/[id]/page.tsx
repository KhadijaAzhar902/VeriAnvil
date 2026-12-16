import { demoParams } from "@/lib/demo-params";
import View from "./View";

export const generateStaticParams = () => demoParams("runs");

export default function Page() {
  return <View />;
}

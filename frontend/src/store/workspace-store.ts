import { create } from "zustand";
import type { Project } from "../types";
type View = "dependency" | "calls" | "flow";
interface State {
  project: Project | null;
  view: View;
  focus: string | null;
  selected: string | null;
  flowFunctionId: string | null;
  file: string | null;
  direction: "downstream" | "upstream";
  depth: number;
  setProject: (project: Project) => void;
  setView: (view: View) => void;
  setFocus: (focus: string | null) => void;
  openFunctionFlow: (id: string) => void;
  setSelected: (selected: string | null) => void;
  forgetEntity: (id: string) => void;
  setFile: (file: string | null) => void;
  setDirection: (direction: "downstream" | "upstream") => void;
  setDepth: (depth: number) => void;
}
export const useStore = create<State>((set) => ({
  project: null,
  view: "dependency",
  focus: null,
  selected: null,
  flowFunctionId: null,
  file: null,
  direction: "downstream",
  depth: 2,
  setProject: (project) =>
    set({
      project,
      selected: null,
      flowFunctionId: null,
      focus: null,
      file: null,
      view: "dependency",
    }),
  setView: (view) => set({ view, focus: null }),
  setFocus: (focus) => set({ focus }),
  openFunctionFlow: (id) =>
    set({ view: "flow", flowFunctionId: id, focus: null }),
  setSelected: (selected) => set({ selected }),
  forgetEntity: (id) =>
    set((state) => ({
      selected: state.selected === id ? null : state.selected,
      focus: state.focus === id ? null : state.focus,
      flowFunctionId: state.flowFunctionId === id ? null : state.flowFunctionId,
    })),
  setFile: (file) => set({ file, focus: null }),
  setDirection: (direction) => set({ direction }),
  setDepth: (depth) => set({ depth }),
}));

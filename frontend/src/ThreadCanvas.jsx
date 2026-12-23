import React from "react";
import {ReactFlow, Background, Controls} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

export default function ThreadCanvas({nodes,edges,onSelect}) {
  return <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{padding:.15,maxZoom:1}}
    minZoom={.1} maxZoom={1.5} nodesDraggable={false} nodesConnectable={false}
    deleteKeyCode={null} edgesFocusable={false} nodesFocusable
    onNodeClick={(_,node)=>onSelect(node.id)}
    zoomOnScroll={false}>
    <Background gap={18}/><Controls showInteractive={false}/>
  </ReactFlow>;
}

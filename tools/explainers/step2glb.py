# STEP assembly -> GLB, keeping part names, colours and the assembly tree.
#   uv run --no-project --python 3.12 --with cadquery-ocp==7.9.3.1.1 tools/explainers/step2glb.py in.step out.glb [deflection_mm]
import sys, time
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.TDF import TDF_LabelSequence
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.RWGltf import RWGltf_CafWriter
from OCP.RWMesh import RWMesh_CoordinateSystem, RWMesh_NameFormat
from OCP.TColStd import TColStd_IndexedDataMapOfStringString
from OCP.Message import Message_ProgressRange

src, dst = sys.argv[1:3]
defl = float(sys.argv[3]) if len(sys.argv) > 3 else .15
t = time.time()
app = XCAFApp_Application.GetApplication_s()
doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
app.InitDocument(doc)
r = STEPCAFControl_Reader()
r.SetNameMode(True); r.SetColorMode(True); r.SetLayerMode(False)
r.ReadFile(src)
r.Transfer(doc, Message_ProgressRange())
print("read", src, round(time.time() - t), "s", flush=True)
tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
free = TDF_LabelSequence()
tool.GetFreeShapes(free)
for i in range(1, free.Length() + 1):
    BRepMesh_IncrementalMesh(tool.GetShape_s(free.Value(i)), defl, False, .35, True)
print("meshed", round(time.time() - t), "s", flush=True)
w = RWGltf_CafWriter(TCollection_AsciiString(dst), True)
w.ChangeCoordinateSystemConverter().SetInputLengthUnit(.001)
w.ChangeCoordinateSystemConverter().SetInputCoordinateSystem(RWMesh_CoordinateSystem.RWMesh_CoordinateSystem_Zup)
w.SetNodeNameFormat(RWMesh_NameFormat.RWMesh_NameFormat_InstanceOrProduct)
w.SetMeshNameFormat(RWMesh_NameFormat.RWMesh_NameFormat_Product)
w.Perform(doc, TColStd_IndexedDataMapOfStringString(), Message_ProgressRange())
print("done", dst, round(time.time() - t), "s", flush=True)

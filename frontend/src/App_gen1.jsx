import { useEffect, useState } from "react";

function App() {
  const [file, setFile] = useState(null);
  const [cell, setCell] = useState(3000);
  const [result, setResult] = useState(null);

  const handleUpload = async () => {
    const formData = new FormData();
    formData.append("dxf", file);
    formData.append("cell", cell);

    const res = await fetch("http://127.0.0.1:5000/api/dxf", {
      method: "POST",
      body: formData
    });

    const data = await res.json();
    setResult(data);
  };

  useEffect(() => {
    if (!result) return;

    const canvas = document.getElementById("canvas");
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, 600, 600);

    const scaleX = 600 / result.bounds.maxx;
    const scaleY = 600 / result.bounds.maxy;
    const scale = Math.min(scaleX, scaleY) * 0.9;

    const offsetX = 20;
    const offsetY = 20;

    result.cell_rects.forEach(({ x, y, w, h }) => {
      const drawX = x * scale + offsetX;
      const drawY = 600 - (y * scale + offsetY) - h * scale;
      ctx.strokeRect(drawX, drawY, w * scale, h * scale);
    });

    ctx.beginPath();
    result.boundary.forEach(([x, y], i) => {
      const drawX = x * scale + offsetX;
      const drawY = 600 - (y * scale + offsetY);

      if (i === 0) ctx.moveTo(drawX, drawY);
      else ctx.lineTo(drawX, drawY);
    });
    ctx.closePath();
    ctx.stroke();
  }, [result]);

  return (
    <div>
      <h1>上传DXF</h1>

      <input type="file" onChange={(e) => setFile(e.target.files[0])} />

      <div>
        <label>CELL：</label>
        <input
          type="number"
          value={cell}
          onChange={(e) => setCell(e.target.value)}
        />
      </div>

      <button onClick={handleUpload}>上传</button>

      {result && (
        <div>
          <p>边界点数：{result.boundary.length}</p>
          <p>有效元胞数：{result.valid_cells.length}</p>
          <canvas
            id="canvas"
            width="600"
            height="600"
            style={{ border: "1px solid black" }}
          ></canvas>
        </div>
      )}
    </div>
  );
}

export default App;
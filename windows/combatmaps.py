"""CombatMaps for Windows: tabletop map viewer with area and fog overlays."""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

try:
    from PIL import Image, ImageDraw, ImageOps, ImageTk
except ImportError as exc:
    raise SystemExit("CombatMaps needs Pillow. Install the packages in requirements-windows.txt.") from exc

try:
    import fitz
except ImportError:
    fitz = None


APPDATA = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "CombatMaps"
RECENTS_PATH = APPDATA / "recent.json"
ZOOM_PRESETS = [0.25, 0.50, 0.75, 1.0, 1.25, 1.50, 2.0, 4.0, 8.0, 16.0]
OVERLAY_KINDS = ("Line", "Circle", "Oval", "Rectangle", "Cone")
SUPPORTED_FILES = ("*.png", "*.jpg", "*.jpeg", "*.gif", "*.bmp", "*.tif", "*.tiff", "*.webp", "*.pdf")


def read_recents() -> list[str]:
    try:
        values = json.loads(RECENTS_PATH.read_text(encoding="utf-8"))
        return [s for s in values if isinstance(s, str) and Path(s).is_file()][:7]
    except (OSError, ValueError, TypeError):
        return []


def write_recents(paths: list[str]) -> None:
    APPDATA.mkdir(parents=True, exist_ok=True)
    RECENTS_PATH.write_text(json.dumps(paths[:7], indent=2), encoding="utf-8")


def pdf_to_image(path: Path) -> Image.Image:
    if fitz is None:
        raise RuntimeError("PDF support needs PyMuPDF. Install the packages in requirements-windows.txt, then reopen the PDF.")
    with fitz.open(path) as document:
        if document.page_count < 1:
            raise RuntimeError("This PDF has no pages.")
        page = document.load_page(0)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


class CombatMapWindow:
    def __init__(self, root: tk.Tk | tk.Toplevel, path: Path, app: "CombatMapsApp"):
        self.window = root
        self.app = app
        self.path = path.resolve()
        self.image = self._load_image(self.path)
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.rotation = 0
        self.fog_visible = False
        self.fog_shape = "circle"
        self.fog_center = [self.image.width / 2, self.image.height / 2]
        self.fog_diameter = min(self.image.size) * 0.45
        self.fog_rect_size = [self.image.width * 0.40, self.image.height * 0.40]
        self.overlays: list[dict] = []
        self.selected_id: str | None = None
        self.drag: dict | None = None
        self._photo = None
        self._build_window()
        self._load_profile()
        self._render()

    def _load_image(self, path: Path) -> Image.Image:
        if path.suffix.lower() == ".pdf":
            return pdf_to_image(path).convert("RGBA")
        with Image.open(path) as source:
            return ImageOps.exif_transpose(source).convert("RGBA")

    def _build_window(self) -> None:
        self.window.title(f"{self.path.name} — CombatMaps")
        self.window.configure(background="black")
        self.window.minsize(640, 420)
        self.window.geometry("1200x800")
        self.canvas = tk.Canvas(self.window, background="black", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.status = tk.StringVar(value="Drag to pan · wheel to zoom · select an overlay to move or resize")
        status = tk.Label(self.window, textvariable=self.status, anchor="w", background="#202020", foreground="#dddddd", padx=8, pady=4)
        status.pack(fill="x", side="bottom")

        self.menu = tk.Menu(self.window)
        file_menu = tk.Menu(self.menu, tearoff=False)
        file_menu.add_command(label="Open map…", accelerator="Ctrl+O", command=self.app.open_dialog)
        file_menu.add_command(label="Open in New Window…", command=self.app.open_new_dialog)
        self.recent_menu = tk.Menu(file_menu, tearoff=False)
        file_menu.add_cascade(label="Open Recent", menu=self.recent_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Close", accelerator="Ctrl+W", command=self._close)
        file_menu.add_command(label="Exit", command=self.app.quit)
        self.menu.add_cascade(label="File", menu=file_menu)

        area_menu = tk.Menu(self.menu, tearoff=False)
        for kind in OVERLAY_KINDS:
            area_menu.add_command(label=kind, command=lambda k=kind.lower(): self.add_overlay(k))
        area_menu.add_separator()
        area_menu.add_command(label="Choose overlay color…", command=self.choose_color)
        area_menu.add_command(label="Delete selected overlay", accelerator="Delete", command=self.delete_selected)
        self.menu.add_cascade(label="Area of Effect", menu=area_menu)

        view_menu = tk.Menu(self.menu, tearoff=False)
        zoom_menu = tk.Menu(view_menu, tearoff=False)
        zoom_menu.add_command(label="Zoom In", accelerator="+", command=self.zoom_in)
        zoom_menu.add_command(label="Zoom Out", accelerator="-", command=self.zoom_out)
        zoom_menu.add_separator()
        for preset in ZOOM_PRESETS:
            zoom_menu.add_command(label=f"{int(preset * 100)}%", command=lambda z=preset: self.set_zoom(z))
        view_menu.add_cascade(label="Zoom", menu=zoom_menu)
        rotate_menu = tk.Menu(view_menu, tearoff=False)
        for degrees in (0, 90, 180, 270):
            rotate_menu.add_command(label=f"{degrees}°", command=lambda d=degrees: self.set_rotation(d))
        view_menu.add_cascade(label="Rotate Map", menu=rotate_menu)
        view_menu.add_separator()
        view_menu.add_command(label="Fog of War", accelerator="F", command=self.toggle_fog)
        view_menu.add_command(label="Re-center Fog Opening", accelerator="R", command=self.recenter_fog)
        view_menu.add_command(label="Toggle Fog Shape", accelerator="T", command=self.toggle_fog_shape)
        view_menu.add_command(label="Full Screen", accelerator="F11", command=self.toggle_fullscreen)
        view_menu.add_cascade(label="Move to Display", menu=self._display_menu(view_menu))
        self.menu.add_cascade(label="Map View", menu=view_menu)
        self.window.configure(menu=self.menu)
        self._refresh_recent_menu()

        self.canvas.bind("<Configure>", lambda _e: self._render())
        self.canvas.bind("<ButtonPress-1>", self._mouse_down)
        self.canvas.bind("<B1-Motion>", self._mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._mouse_up)
        self.canvas.bind("<MouseWheel>", self._mouse_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._mouse_wheel_delta(e, 120))
        self.canvas.bind("<Button-5>", lambda e: self._mouse_wheel_delta(e, -120))
        self.canvas.bind("<Button-3>", self._context_menu)
        self.window.bind("<Control-o>", lambda _e: self.app.open_dialog())
        self.window.bind("<Control-w>", lambda _e: self._close())
        self.window.bind("<Delete>", lambda _e: self.delete_selected())
        self.window.bind("<BackSpace>", lambda _e: self.delete_selected())
        self.window.bind("<plus>", lambda _e: self.zoom_in())
        self.window.bind("<equal>", lambda _e: self.zoom_in())
        self.window.bind("<minus>", lambda _e: self.zoom_out())
        self.window.bind("f", lambda _e: self.toggle_fog())
        self.window.bind("r", lambda _e: self.recenter_fog())
        self.window.bind("t", lambda _e: self.toggle_fog_shape())
        self.window.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.window.bind("<Escape>", self._escape_fullscreen)
        self.window.protocol("WM_DELETE_WINDOW", self._close)

    def _display_menu(self, parent: tk.Menu) -> tk.Menu:
        menu = tk.Menu(parent, tearoff=False)
        try:
            from ctypes import wintypes
            monitors = []
            callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
            def collect(_monitor, _dc, rect_ptr, _data):
                r = rect_ptr.contents
                monitors.append((r.left, r.top, r.right, r.bottom))
                return 1
            callback = callback_type(collect)
            ctypes.windll.user32.EnumDisplayMonitors(None, None, callback, 0)
            for i, (left, top, right, bottom) in enumerate(monitors):
                menu.add_command(label=f"Display {i + 1} ({right-left}×{bottom-top})", command=lambda r=(left, top, right, bottom): self._move_to_display(r))
        except Exception:
            menu.add_command(label="Display selection unavailable", state="disabled")
        return menu

    def _move_to_display(self, rect: tuple[int, int, int, int]) -> None:
        left, top, right, bottom = rect
        self.window.attributes("-fullscreen", False)
        self.window.geometry(f"{right-left}x{bottom-top}{left:+d}{top:+d}")
        self.window.after(150, lambda: self.window.attributes("-fullscreen", True))

    def _refresh_recent_menu(self) -> None:
        self.recent_menu.delete(0, "end")
        paths = read_recents()
        if not paths:
            self.recent_menu.add_command(label="No Recent Maps", state="disabled")
            return
        for item in paths:
            self.recent_menu.add_command(label=Path(item).name, command=lambda p=item: self.app.open_path(Path(p)))
        self.recent_menu.add_separator()
        self.recent_menu.add_command(label="Clear Recent Maps", command=self.app.clear_recents)

    def _profile_path(self) -> Path:
        key = hashlib.sha256(str(self.path).casefold().encode("utf-8")).hexdigest()
        return APPDATA / "Profiles" / f"{key}.json"

    def _load_profile(self) -> None:
        try:
            data = json.loads(self._profile_path().read_text(encoding="utf-8"))
            self.zoom = max(0.05, min(20.0, float(data.get("zoom", 1.0))))
            self.pan_x, self.pan_y = data.get("pan_offset", [0, 0])
            self.rotation = int(data.get("rotation", 0)) % 360
            self.fog_visible = bool(data.get("fog_visible", False))
            self.fog_shape = data.get("fog_shape", "circle")
            self.fog_center = data.get("fog_center", self.fog_center)
            self.fog_diameter = float(data.get("fog_diameter", self.fog_diameter))
            self.fog_rect_size = data.get("fog_rect_size", self.fog_rect_size)
            self.overlays = data.get("overlays", [])
        except (OSError, ValueError, TypeError):
            pass

    def _save_profile(self) -> None:
        target = self._profile_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        profile = {"zoom": self.zoom, "pan_offset": [self.pan_x, self.pan_y], "rotation": self.rotation,
                   "fog_visible": self.fog_visible, "fog_shape": self.fog_shape, "fog_center": self.fog_center,
                   "fog_diameter": self.fog_diameter, "fog_rect_size": self.fog_rect_size, "overlays": self.overlays}
        target.write_text(json.dumps(profile, indent=2), encoding="utf-8")

    def _close(self) -> None:
        self._save_profile()
        self.app.close_window(self)

    def _viewport(self) -> tuple[int, int]:
        return max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())

    def _to_view(self, point: tuple[float, float]) -> tuple[float, float]:
        w, h = self._viewport()
        dx, dy = point[0] - self.image.width / 2, point[1] - self.image.height / 2
        theta = math.radians(self.rotation)
        return (w / 2 + self.pan_x + self.zoom * (dx * math.cos(theta) - dy * math.sin(theta)),
                h / 2 + self.pan_y + self.zoom * (dx * math.sin(theta) + dy * math.cos(theta)))

    def _to_image(self, point: tuple[float, float]) -> tuple[float, float]:
        w, h = self._viewport()
        dx = (point[0] - w / 2 - self.pan_x) / self.zoom
        dy = (point[1] - h / 2 - self.pan_y) / self.zoom
        theta = math.radians(-self.rotation)
        return (dx * math.cos(theta) - dy * math.sin(theta) + self.image.width / 2,
                dx * math.sin(theta) + dy * math.cos(theta) + self.image.height / 2)

    def _render_map(self, w: int, h: int) -> Image.Image:
        theta=math.radians(self.rotation);cosine=math.cos(theta);sine=math.sin(theta);scale=max(self.zoom,0.0001)
        view_cx=w/2+self.pan_x;view_cy=h/2+self.pan_y;image_cx=self.image.width/2;image_cy=self.image.height/2
        a=cosine/scale;b=sine/scale;d=-sine/scale;e=cosine/scale
        affine=(a,b,image_cx-a*view_cx-b*view_cy,d,e,image_cy-d*view_cx-e*view_cy)
        return self.image.transform((w,h),Image.Transform.AFFINE,affine,resample=Image.Resampling.BICUBIC,fillcolor=(0,0,0,255))

    def _render(self) -> None:
        if not hasattr(self, "canvas") or not self.window.winfo_exists():
            return
        w, h = self._viewport()
        self.canvas.delete("all")
        self.canvas.configure(background="black")
        image = self._render_map(w,h)
        self._photo = ImageTk.PhotoImage(image)
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw", tags="map")

        if self.fog_visible:
            self._draw_fog(w, h)
        self._draw_overlays()
        self.canvas.tag_raise("overlay")
        zoom_label = f"{self.zoom*100:.0f}%"
        self.status.set(f"{self.path.name}  ·  Zoom {zoom_label}  ·  Rotate: wheel over selected area  ·  Drag blank map to pan  ·  Ctrl+O opens a map")
        self._refresh_recent_menu()

    def _draw_fog(self, w: int, h: int) -> None:
        veil = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(veil)
        draw.rectangle((0, 0, w, h), fill=(125, 125, 130, 190))
        cx, cy = self._to_view(tuple(self.fog_center))
        if self.fog_shape == "circle":
            r = max(10, self.fog_diameter * self.zoom / 2)
            rect = (cx-r, cy-r, cx+r, cy+r)
            draw.ellipse(rect, fill=(0, 0, 0, 0), outline=(235, 235, 235, 170), width=2)
            photo = ImageTk.PhotoImage(veil)
            self.canvas.create_image(0, 0, image=photo, anchor="nw", tags=("fog",))
            self._fog_photo = photo
            return
        rw, rh = self.fog_rect_size[0]*self.zoom/2, self.fog_rect_size[1]*self.zoom/2
        rect = (cx-rw, cy-rh, cx+rw, cy+rh)
        draw.rectangle(rect, fill=(0, 0, 0, 0), outline=(235, 235, 235, 170), width=2)
        photo = ImageTk.PhotoImage(veil)
        self.canvas.create_image(0, 0, image=photo, anchor="nw", tags=("fog",))
        self._fog_photo = photo
        if self.fog_shape == "rectangle":
            for hx, hy in ((rect[0], rect[1]), (rect[2], rect[1]), (rect[0], rect[3]), (rect[2], rect[3])):
                self.canvas.create_rectangle(hx-7, hy-7, hx+7, hy+7, fill="white", outline="black", tags=("overlay", "fog-handle"))

    def _rotate_overlay_point(self, point: tuple[float, float], overlay: dict) -> tuple[float, float]:
        x, y, width, height = overlay["rect"]
        angle = float(overlay.get("rotation", 0.0))
        cx, cy = x + width/2, y + height/2
        dx,dy=point[0]-cx,point[1]-cy
        return (cx+dx*math.cos(angle)-dy*math.sin(angle),cy+dx*math.sin(angle)+dy*math.cos(angle))

    def _overlay_points(self, overlay: dict) -> list[tuple[float, float]]:
        x, y, width, height = overlay["rect"]
        corners=[(x,y),(x+width,y),(x+width,y+height),(x,y+height)]
        return [self._rotate_overlay_point(p,overlay) for p in corners]

    def _draw_overlays(self) -> None:
        for overlay in self.overlays:
            points = self._overlay_points(overlay)
            view = [self._to_view(p) for p in points]
            kind = overlay.get("kind", "rectangle")
            color = overlay.get("color", "#00d6c7")
            selected = overlay.get("id") == self.selected_id
            if kind == "line":
                x, y, width, height = overlay["rect"]
                start, end = self._to_view(self._rotate_overlay_point((x,y),overlay)), self._to_view(self._rotate_overlay_point((x+width,y+height),overlay))
                self.canvas.create_line(*start, *end, fill=color, width=max(3, 6*self.zoom), tags=("overlay",))
            elif kind == "circle" or kind == "oval":
                x, y, width, height = overlay["rect"]
                cx, cy = x+width/2, y+height/2
                rx, ry = width/2, (height/2 if kind == "oval" else width/2)
                theta=float(overlay.get("rotation",0.0))
                ellipse=[]
                for step in range(48):
                    a=2*math.pi*step/48;dx=rx*math.cos(a);dy=ry*math.sin(a)
                    ellipse.append(self._to_view(self._rotate_overlay_point((cx+dx,cy+dy),overlay)))
                self.canvas.create_polygon(*[c for p in ellipse for c in p], fill=color, stipple="gray50", outline=color, width=2, smooth=True, tags=("overlay",))
            elif kind == "cone":
                x, y, width, height = overlay["rect"]
                tri = [self._to_view(self._rotate_overlay_point((x+width/2, y),overlay)), view[1], view[2]]
                self.canvas.create_polygon(*[c for p in tri for c in p], fill=color, stipple="gray50", outline=color, width=2, tags=("overlay",))
            else:
                self.canvas.create_polygon(*[c for p in view for c in p], fill=color, stipple="gray50", outline=color, width=2, tags=("overlay",))
            if selected:
                for px, py in view:
                    self.canvas.create_oval(px-3, py-3, px+3, py+3, fill="white", outline="black", tags=("overlay",))
                hx, hy = self._to_view((overlay["rect"][0]+overlay["rect"][2], overlay["rect"][1]+overlay["rect"][3]))
                self.canvas.create_rectangle(hx-6, hy-6, hx+6, hy+6, fill="white", outline="black", tags=("overlay", "resize-handle"))

    def _fog_opening(self) -> tuple[float, float, float, float]:
        cx, cy = self._to_view(tuple(self.fog_center))
        if self.fog_shape == "circle":
            radius = self.fog_diameter * self.zoom / 2
            return cx-radius, cy-radius, cx+radius, cy+radius
        rw, rh = self.fog_rect_size[0]*self.zoom/2, self.fog_rect_size[1]*self.zoom/2
        return cx-rw, cy-rh, cx+rw, cy+rh

    def _fog_is_outside(self, x: float, y: float) -> bool:
        left, top, right, bottom = self._fog_opening()
        if self.fog_shape == "circle":
            return math.hypot(x-(left+right)/2, y-(top+bottom)/2) > (right-left)/2
        return not (left <= x <= right and top <= y <= bottom)

    def _mouse_down(self, event) -> None:
        self.canvas.focus_set()
        point = (event.x, event.y)
        if self.fog_visible:
            left, top, right, bottom = self._fog_opening()
            if self.fog_shape == "rectangle":
                corners = [(left,top,"ul"),(right,top,"ur"),(left,bottom,"ll"),(right,bottom,"lr")]
                hit = next((corner for x,y,corner in corners if abs(event.x-x)<12 and abs(event.y-y)<12), None)
                if hit:
                    self.drag = {"mode":"fog_resize", "corner":hit, "rect":(left,top,right,bottom)}
                    return
            if self._fog_is_outside(*point):
                self.drag = {"mode":"fog_move", "start":point, "center":tuple(self.fog_center)}
                return
        image_point = self._to_image(point)
        overlay = self._hit_overlay(image_point)
        if overlay:
            self.selected_id = overlay["id"]
            x,y,w,h = overlay["rect"]
            resize = abs(image_point[0]-(x+w)) < 14/self.zoom and abs(image_point[1]-(y+h)) < 14/self.zoom
            self.drag = {"mode":"overlay_resize" if resize else "overlay_move", "start":image_point, "original":list(overlay["rect"]), "overlay":overlay}
        else:
            self.selected_id = None
            self.drag = {"mode":"pan", "start":point, "pan":(self.pan_x,self.pan_y)}
        self._render()

    def _mouse_drag(self, event) -> None:
        if not self.drag:
            return
        mode = self.drag["mode"]
        if mode == "pan":
            sx,sy = self.drag["start"]
            self.pan_x = self.drag["pan"][0] + event.x-sx
            self.pan_y = self.drag["pan"][1] + event.y-sy
        elif mode == "fog_move":
            start_image = self._to_image(self.drag["start"])
            now_image = self._to_image((event.x,event.y))
            self.fog_center[0] = self.drag["center"][0] + now_image[0]-start_image[0]
            self.fog_center[1] = self.drag["center"][1] + now_image[1]-start_image[1]
        elif mode == "fog_resize":
            left,top,right,bottom = self.drag["rect"]
            corner=self.drag["corner"]
            if "l" in corner: left=min(event.x,right-20)
            else: right=max(event.x,left+20)
            if "u" in corner: top=min(event.y,bottom-20)
            else: bottom=max(event.y,top+20)
            self.fog_center=list(self._to_image(((left+right)/2,(top+bottom)/2)))
            self.fog_rect_size=[(right-left)/self.zoom,(bottom-top)/self.zoom]
        else:
            overlay=self.drag["overlay"]
            start=self.drag["start"]
            current=self._to_image((event.x,event.y))
            original=self.drag["original"]
            if mode == "overlay_move":
                overlay["rect"]=[original[0]+current[0]-start[0],original[1]+current[1]-start[1],original[2],original[3]]
            else:
                width=max(8/self.zoom,current[0]-original[0]);height=max(8/self.zoom,current[1]-original[1])
                if overlay["kind"] in ("circle","cone"): width=height=max(width,height)
                overlay["rect"]=[original[0],original[1],width,height]
        self._render()

    def _mouse_up(self, _event) -> None:
        self.drag=None
        self._save_profile()

    def _mouse_wheel(self, event) -> None:
        self._mouse_wheel_delta(event, event.delta)

    def _mouse_wheel_delta(self, event, delta: int) -> None:
        factor=math.pow(1.0045, delta)
        if self.fog_visible and self._fog_is_outside(event.x,event.y):
            if self.fog_shape == "circle": self.fog_diameter=max(20/self.zoom,min(max(self.image.size)*2,self.fog_diameter*factor))
            else: self.fog_rect_size=[max(20/self.zoom,min(max(self.image.size)*2,s*factor)) for s in self.fog_rect_size]
        elif self.selected_id:
            target=next((o for o in self.overlays if o["id"]==self.selected_id),None)
            if target: target["rotation"] = target.get("rotation",0)+delta*0.015
        else:
            before=self._to_image((event.x,event.y))
            self.zoom=max(0.05,min(20.0,self.zoom*factor))
            after=self._to_view(before)
            self.pan_x+=event.x-after[0]
            self.pan_y+=event.y-after[1]
        self._render()

    def _hit_overlay(self, point: tuple[float,float]) -> dict | None:
        x,y=point
        for overlay in reversed(self.overlays):
            points=self._overlay_points(overlay)
            xs=[p[0] for p in points];ys=[p[1] for p in points]
            pad=12/self.zoom
            if min(xs)-pad <= x <= max(xs)+pad and min(ys)-pad <= y <= max(ys)+pad:
                return overlay
        return None

    def add_overlay(self, kind: str) -> None:
        side=min(self.image.size)*0.25
        self.overlays.append({"id":os.urandom(8).hex(),"kind":kind,"rect":[(self.image.width-side)/2,(self.image.height-side)/2,side,side],"color":"#00d6c7","rotation":0.0})
        self.selected_id=self.overlays[-1]["id"]
        self._render();self._save_profile()

    def choose_color(self) -> None:
        selected=next((o for o in self.overlays if o["id"]==self.selected_id),None)
        if not selected:
            messagebox.showinfo("CombatMaps", "Select an area overlay first.", parent=self.window);return
        value=colorchooser.askcolor(selected.get("color","#00d6c7"), parent=self.window, title="Area overlay color")[1]
        if value: selected["color"]=value;self._render();self._save_profile()

    def delete_selected(self) -> None:
        if self.selected_id:
            self.overlays=[o for o in self.overlays if o["id"]!=self.selected_id]
            self.selected_id=None;self._render();self._save_profile()

    def _context_menu(self, event) -> None:
        menu=tk.Menu(self.window,tearoff=False)
        for kind in OVERLAY_KINDS: menu.add_command(label=f"Add {kind}",command=lambda k=kind.lower():self.add_overlay(k))
        menu.add_separator();menu.add_command(label="Choose overlay color…",command=self.choose_color)
        if self.selected_id: menu.add_command(label="Delete selected area",command=self.delete_selected)
        menu.tk_popup(event.x_root,event.y_root)

    def set_zoom(self, zoom: float) -> None:
        self.zoom=max(0.05,min(20.0,zoom));self._render();self._save_profile()

    def zoom_in(self) -> None:
        self.set_zoom(next((z for z in ZOOM_PRESETS if z>self.zoom+0.0001),20.0))

    def zoom_out(self) -> None:
        self.set_zoom(next((z for z in reversed(ZOOM_PRESETS) if z<self.zoom-0.0001),0.05))

    def set_rotation(self, degrees: int) -> None:
        self.rotation=degrees%360;self._render();self._save_profile()

    def toggle_fog(self) -> None:
        self.fog_visible=not self.fog_visible;self._render();self._save_profile()

    def toggle_fog_shape(self) -> None:
        self.fog_shape="rectangle" if self.fog_shape=="circle" else "circle";self._render();self._save_profile()

    def recenter_fog(self) -> None:
        self.fog_center=list(self._to_image((self._viewport()[0]/2,self._viewport()[1]/2)));self._render();self._save_profile()

    def toggle_fullscreen(self) -> None:
        current=bool(self.window.attributes("-fullscreen"));self.window.attributes("-fullscreen",not current)

    def _escape_fullscreen(self, _event) -> None:
        if self.window.attributes("-fullscreen"): self.window.attributes("-fullscreen",False)


class CombatMapsApp:
    def __init__(self):
        self.root=tk.Tk()
        self.root.withdraw()
        self.windows: list[CombatMapWindow] = []
        self.root.bind("<Control-o>",lambda _e:self.open_dialog())
        self.root.bind("<Control-w>",lambda _e:self.quit())
        if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
            self.open_path(Path(sys.argv[1]))
        else:
            self.open_dialog()

    def open_dialog(self) -> None:
        path=filedialog.askopenfilename(parent=self.root,title="Open a map",filetypes=[("Map files",SUPPORTED_FILES),("All files","*.*")])
        if path:self.open_path(Path(path))
        elif not self.windows:self.root.after(100,self.quit)

    def open_new_dialog(self) -> None:
        path=filedialog.askopenfilename(parent=self.root,title="Open map in a new window",filetypes=[("Map files",SUPPORTED_FILES),("All files","*.*")])
        if path:self.open_path(Path(path))

    def open_path(self, path: Path) -> None:
        target = None
        try:
            target=tk.Toplevel(self.root)
            viewer=CombatMapWindow(target,path,self)
            self.windows.append(viewer)
            recent=read_recents();key=str(path.resolve());recent=[p for p in recent if p.casefold()!=key.casefold()];recent.insert(0,key);write_recents(recent)
            viewer._refresh_recent_menu()
            target.deiconify()
            target.state("zoomed")
        except Exception as exc:
            if target:
                try:target.destroy()
                except tk.TclError:pass
            messagebox.showerror("Could not open map",str(exc),parent=self.root)

    def close_window(self, viewer: CombatMapWindow) -> None:
        if viewer in self.windows:self.windows.remove(viewer)
        try:viewer.window.destroy()
        except tk.TclError:pass
        if not self.windows:self.root.destroy()

    def clear_recents(self) -> None:
        write_recents([])
        for viewer in self.windows:viewer._refresh_recent_menu()

    def quit(self) -> None:
        for viewer in self.windows:
            try:viewer._save_profile()
            except Exception:pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    CombatMapsApp().run()

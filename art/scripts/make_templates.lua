-- Generates blank card templates at candidate sizes so the card resolution can be chosen
-- by drawing on them. 64x88 matches a real card ratio (~0.72). Run headless:
--   aseprite -b --script art/scripts/make_templates.lua
-- Output: art/templates/card-<w>x<h>.aseprite

local SIZES = { { 32, 48 }, { 48, 64 }, { 64, 88 }, { 64, 96 } }
local OUT_DIR = "art/templates"

local PAPER = Color { r = 244, g = 236, b = 216 }
local INK = Color { r = 34, g = 32, b = 52 }
local GUIDE = Color { r = 90, g = 200, b = 250, a = 110 }

local function corner_cut(x, y, w, h, r)
  -- true when (x, y) lies outside a rounded corner of radius r (stepped, pixel-art style)
  local dx = math.max(r - x, x - (w - 1 - r), 0)
  local dy = math.max(r - y, y - (h - 1 - r), 0)
  return dx > 0 and dy > 0 and (dx + dy) > r
end

local function on_border(x, y, w, h, r)
  if corner_cut(x, y, w, h, r) then return false end
  if x == 0 or y == 0 or x == w - 1 or y == h - 1 then return true end
  -- a pixel next to a cut corner pixel is part of the outline
  for _, d in ipairs({ { -1, 0 }, { 1, 0 }, { 0, -1 }, { 0, 1 } }) do
    if corner_cut(x + d[1], y + d[2], w, h, r) then return true end
  end
  return false
end

local function fill_layer(sprite, layer, fn)
  local img = Image(sprite.width, sprite.height, ColorMode.RGB)
  for y = 0, sprite.height - 1 do
    for x = 0, sprite.width - 1 do
      local c = fn(x, y)
      if c then img:drawPixel(x, y, c) end
    end
  end
  sprite:newCel(layer, 1, img, Point(0, 0))
end

local function make(w, h)
  local r = math.max(2, w // 16)
  local index_w, index_h = math.max(5, w // 6), math.max(9, h // 5)
  local margin = math.max(2, w // 16)

  local sprite = Sprite(w, h, ColorMode.RGB)
  local base = sprite.layers[1]
  base.name = "base"
  fill_layer(sprite, base, function(x, y)
    if not corner_cut(x, y, w, h, r) then return PAPER end
  end)

  local frame = sprite:newLayer()
  frame.name = "frame"
  fill_layer(sprite, frame, function(x, y)
    if on_border(x, y, w, h, r) then return INK end
  end)

  for _, name in ipairs({ "art", "suit", "rank" }) do
    sprite:newLayer().name = name
  end

  -- guides: top-left and bottom-right index boxes (rank + suit), and the art area
  local guides = sprite:newLayer()
  guides.name = "guides"
  local ax0, ay0 = margin + index_w + 1, margin
  local ax1, ay1 = w - 1 - margin - index_w - 1, h - 1 - margin
  fill_layer(sprite, guides, function(x, y)
    local in_tl = x >= margin and x < margin + index_w and y >= margin and y < margin + index_h
    local in_br = x > w - 1 - margin - index_w and x <= w - 1 - margin
      and y > h - 1 - margin - index_h and y <= h - 1 - margin
    local art_edge = (x == ax0 or x == ax1) and y >= ay0 and y <= ay1
      or (y == ay0 or y == ay1) and x >= ax0 and x <= ax1
    if in_tl or in_br or art_edge then return GUIDE end
  end)
  guides.opacity = 160

  local path = string.format("%s/card-%dx%d.aseprite", OUT_DIR, w, h)
  sprite:saveAs(path)
  sprite:close()
  print("wrote " .. path)
end

for _, s in ipairs(SIZES) do make(s[1], s[2]) end

-- Helpers for scene scripts. draw(points, look) adds one shape; it is redrawn on every frame.
local _look = {}
local function _color(c, a) local v = LM.ColorVector:new_local() v:Set(c[1], c[2], c[3], c[4] or 1) return v end

local function _prepare(moho)
	frame = moho.frame
	fps = moho.document:Fps()
	time = math.max(0, frame - 1) / fps
	-- Moho draws into the selected layer, which is not always the one this script belongs to.
	moho:SetSelLayer(moho.layer, false, false)
	mesh = moho:LayerAsVector(moho.layer):Mesh()
	mesh:Clear()
end

function draw(points, look)
	look = look or {}
	local moho, first = _moho, mesh:CountPoints()
	local v = LM.Vector2:new_local()
	mesh:SelectNone()
	for i, p in ipairs(points) do
		v:Set(p[1], p[2])
		if i == 1 then mesh:AddLonePoint(v, 0) else mesh:AppendPoint(v, 0) end
	end
	local last = mesh:CountPoints() - 1
	if look.closed ~= false and look.fill then
		v:Set(points[1][1], points[1][2])
		mesh:AppendPoint(v, 0)
		mesh:WeldPoints(last + 1, first, 0)
	end
	for i = first, mesh:CountPoints() - 1 do
		mesh:Point(i).fSelected = true
		mesh:Point(i):SetCurvature(look.smooth or 0.3, 0)
		if look.widths then
			local n = mesh:CountPoints() - first
			local at = (i - first) / math.max(1, n - 1) * (#look.widths - 1)
			local k = math.min(math.floor(at), #look.widths - 2)
			mesh:Point(i).fWidth:SetValue(0, look.widths[k + 1] + (look.widths[k + 2] - look.widths[k + 1]) * (at - k))
		end
	end
	local id = moho:CreateShape(look.fill ~= nil, false, 0)
	if id < 0 then return end
	local shape = mesh:Shape(id)
	shape.fHasFill = look.fill ~= nil
	shape.fHasOutline = look.line ~= nil
	if look.fill then shape.fMyStyle.fFillCol:SetValue(0, _color(look.fill)) end
	if look.line then
		shape.fMyStyle.fLineCol:SetValue(0, _color(look.line))
		shape.fMyStyle.fLineWidth = (look.width or 3) / 720
	end
	return shape
end

function circle(x, y, r, look)
	draw({{x + r, y}, {x, y + r}, {x - r, y}, {x, y - r}}, setmetatable({smooth = 0.39}, {__index = look}))
end

function LayerScript(moho)
	if _busy then return end    -- selecting a layer makes Moho run its script again
	_busy = true
	_moho = moho
	local ok, message = pcall(function() _prepare(moho) Frame(moho) end)
	_busy = false
	if not ok then
		local log = io.open((moho.document:Path():match("^(.*[/\\])") or "") .. _log, "w")
		if log then log:write(tostring(message), "\n") log:close() end
	end
end

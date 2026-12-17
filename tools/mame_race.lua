-- Full-course regression. Drive only through MAME ports. The game never
-- invokes this script for interactive play. Race 2 deliberately misses turns.
local machine = manager.machine
local cpu = machine.devices[":maincpu"].spaces["program"]
local screen = machine.screens[":screen"]
local out = os.getenv("BAJA_RACE_DIR")
local buttons = {}
local ids = {p1left=1, p1right=2, p1a=4, p1b=8, ["1playerstart"]=16,
             start1=16, p1start=16, p1c=32}
for _, port in pairs(machine.ioport.ports) do
    for key, field in pairs(port.fields) do
        local id = ids[key:lower():gsub("[^a-z0-9]", "")]
        if id and field.enabled then buttons[id] = field end
    end
end
local function press(input)
    for id, field in pairs(buttons) do field:set_value((input & id) ~= 0 and 1 or 0) end
end
local function photo(name)
    if out then
        local err = screen:snapshot(out .. "/" .. name .. ".png")
        if err then error(tostring(err)) end
    end
end
local function check(ok, msg)
    if not ok then
        press(0)
        emu.print_error("RACE_FAIL " .. msg)
        machine:exit()
        return false
    end
    return true
end
local prev, phase_start, tick, runs, peak, slots = -1, 0, -1, 0, 0, 0
local most, dirt, frozen, stalled, last_field, samples = 0, 0, 0, 0, 0, 0
local first, first_place, ready = 0, 0, false
local captures = {[23]="launch",[94]="pack",[191]="boost",[252]="bend",
    [305]="slide",[400]="crest",[553]="coast",[744]="braking",
    [854]="pause",[1237]="chase",[1550]="split",[1962]="hills",[2522]="sprint"}
race_sub = emu.add_machine_frame_notifier(function()
    if cpu:read_u32(0x100040) ~= 0x42414a41 then return end
    if not ready then
        for id = 0,5 do if not check(buttons[1 << id], "missing P1 input") then return end end
        ready = true
    end
    local frame = cpu:read_u32(0x100044)
    if tick == frame then return end
    tick = frame
    local state = cpu:read_u8(0x100078)
    local field = cpu:read_u32(0x100008)
    local distance = cpu:read_i32(0x100048)
    local lateral = cpu:read_i32(0x10004c)
    local speed = cpu:read_i32(0x100050)
    if prev ~= state then
        if state == 4 then
            if not check(speed == 0 and distance == 0, "grid not stationary") then return end
            first = field
        end
        phase_start, prev = frame, state
    end
    local t, mask = frame - phase_start, 0
    peak = math.max(peak, cpu:read_u16(0x100016))
    slots = math.max(slots, cpu:read_u16(0x10000c))
    if not check(peak <= 96 and slots <= 380 and cpu:read_u16(0x100010)==0 and
        cpu:read_u16(0x100012)==0 and cpu:read_u16(0x10001a)==0,"video budget at " .. frame) then return end
    if state == 0 and t == 85 then photo("splash")
    elseif state == 1 then
        if t == 32 then photo("title") end
        if t < 60 and (t % 20 == 0) then mask = 4 end
        if t == 65 then mask = 16 end
    elseif state == 2 then
        if t == 15 and runs == 0 then photo("max") end
        if t == 25 then mask = runs == 0 and 2 or 1 end
        if t == 45 then
            if not check(cpu:read_u8(0x100079) == (runs == 0 and 1 or 0), "driver selection lost") then return end
            if runs == 0 then photo("select") end
        end
        if t == 55 then mask = 4 end
    elseif state == 3 then
        if t == 20 and runs == 0 then photo("grid") end
    elseif state == 4 then
        if t > 2 and field - last_field > 2 then
            stalled = stalled + 1
            emu.print_info(string.format("RACE slow tick=%d t=%d delta=%d",frame,t,field-last_field))
        end
        samples = samples + 1
        most = math.max(most, speed)
        if cpu:read_u8(0x10007a) == 2 then dirt = dirt + 1 end
        mask = 4
        if runs == 0 then
            if lateral > 5500 then mask = 5 elseif lateral < -5500 then mask = 6 end
            if t % 100 == 70 then mask = mask | 32 end
            if t >= 299 and t <= 306 then mask = t < 302 and 10 or 6 end
            if t >= 739 and t < 746 then mask = 8 end
            if t == 840 or t == 875 then mask = 16 end
            if t == 843 then frozen = distance end
            if t == 871 and not check(distance == frozen, "pause moved") then return end
            if captures[t] then photo(captures[t]) end
            if t >= 185 and t < 193 then photo("flow" .. (t - 185)) end
        elseif runs == 2 then
            if lateral > 4096 then mask = 5 elseif lateral < -4096 then mask = 6 end
            if t % 45 == 30 then mask = mask | 32 end
            if t == 1000 then photo("delta") end
        else
            if t >= 375 and t < 490 then mask = 6 end
            if t == 440 then photo("rough") end
        end
    elseif state == 5 then
        if t == 10 then
            local place = cpu:read_u8(0x10007b)
            local passes = cpu:read_u32(0x100070)
            emu.print_info(string.format("RACE finish=%d position=%d passes=%d contacts=%d fields=%d",
                runs+1,place,passes,cpu:read_u32(0x10006c),field-first-20))
            if runs == 0 then
                first_place = place
                if not check(passes > 0 and most > 55000, "pass or C boost missing") then return end
            elseif runs == 1 then
                if not check(place > first_place and dirt > 60, "no penalty for missed bends") then return end
            elseif not check(cpu:read_u8(0x100079) == 0 and passes > 0, "Max replay failed") then return end
        end
        if t == 50 then
            photo("finish" .. (runs + 1))
            runs = runs + 1
            if runs == 1 then mask = 16
            elseif runs == 2 then mask = 8
            else
                emu.print_info(string.format("RACE_PASS frames=%d peak=%d slots=%d slow=%d speed=%d dirt=%d",
                    samples,peak,slots,stalled,most,dirt))
                machine:exit()
            end
        end
    end
    press(mask)
    last_field = field
end)

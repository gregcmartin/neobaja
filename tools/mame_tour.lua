-- Full tour from button inputs. Explicit test target only.
local m = manager.machine
local mem = m.devices[":maincpu"].spaces.program
local out = assert(os.getenv("BAJA_TOUR_DIR"))
local leg_address = assert(tonumber(os.getenv("BAJA_LEG_ADDR")))
local ids = {p1left=1,p1right=2,p1a=4,p1b=8,["1playerstart"]=16,start1=16,
             p1start=16,p1c=32,p1up=64,p1down=128}
local buttons = {}
for _,port in pairs(m.ioport.ports) do
    for key,field in pairs(port.fields) do
        local id = ids[key:lower():gsub("[^a-z0-9]", "")]
        if id and field.enabled then buttons[id] = field end
    end
end
local function press(mask)
    for id,field in pairs(buttons) do field:set_value((mask & id) ~= 0 and 1 or 0) end
end
local function fail(note)
    press(0)
    emu.print_error("TOUR_FAIL " .. note)
    m:exit()
end
local function photo(name)
    local err = m.screens[":screen"]:snapshot(out .. "/" .. name .. ".png")
    if err then fail(tostring(err)) end
end
local names = {"coast","valle","ojos","felipe"}
local shots = {[43]="gridpack",[102]="pack",[245]="turn",[415]="pursuit",
               [600]="bends",[808]="straight",[1060]="climb",[1260]="middle",
               [1530]="descent",[1814]="sweep",[2050]="split",[2390]="finishrun"}
local previous,tick,start,lastfield = -1,-1,0,0
local complete,peak,slots,slow,frames = 0,0,0,0,0
local checked, music = false, 0
local select_times = {[6]=0,[24]=1,[42]=2,[60]=3,[78]=0,[97]=3,[116]=0}
local prev_distance = 0
tour_sub = emu.add_machine_frame_notifier(function()
    if mem:read_u32(0x100040) ~= 0x42414a41 then return end
    local frame = mem:read_u32(0x100044)
    if frame == tick then return end
    tick = frame
    local phase = mem:read_u8(0x100078)
    local index = mem:read_u8(leg_address)
    local field = mem:read_u32(0x100008)
    local distance = mem:read_i32(0x100048)
    local lateral = mem:read_i32(0x10004c)
    if index > 3 then return fail("unknown stage") end
    local id = names[index+1]
    local song = mem:read_u8(0x100029)
    if song>=0x21 and song<=0x24 then music=music | (1 << (song-0x21)) end
    if mem:read_u8(0x10002c)~=0 then return fail("audio queue overflow") end
    if previous ~= phase then
        emu.print_info(string.format("TOUR %s phase=%d field=%d time=%.3f", id,phase,field,m.time:as_double()))
        previous,start = phase,frame
        if phase == 4 and (distance ~= 0 or mem:read_i32(0x100050) ~= 0) then return fail("moving grid") end
        if phase == 4 then prev_distance = 0 end
    end
    local t,mask = frame-start,0
    if not checked then
        for i=0,7 do if not buttons[1<<i] then return fail("missing button "..i) end end
        checked = true
    end
    peak = math.max(peak,mem:read_u16(0x100016))
    slots = math.max(slots,mem:read_u16(0x10000c))
    if peak>96 or slots>380 or mem:read_u16(0x100010)~=0 or mem:read_u16(0x100012)~=0 or
        mem:read_u16(0x10001a)~=0 then return fail("sprite budget "..id.." "..t) end
    if phase == 1 then
        if t==20 then photo("title") end
        if t==45 then mask=16 end
    elseif phase == 2 then
        if complete == 4 then
            if index~=0 then return fail("tour did not reset") end
            if t==45 then
                if slow>0 then return fail("late racing frames "..slow) end
                if music~=15 then return fail("missing soundtrack, mask "..music) end
                emu.print_info(string.format("TOUR_PASS stages=%d ticks=%d peak=%d slots=%d slow=%d songs=4",
                    complete,frames,peak,slots,slow))
                m:exit()
            end
        else
            if select_times[t] then
                if index~=select_times[t] then return fail("course selector "..t) end
                photo(id.."_select")
            end
            -- A quick driver tap straight after a course change must register.
            if t==13 then mask=2 end
            if t==24 and mem:read_u8(0x100079)~=1 then return fail("driver tap lost") end
            if t==26 then mask=1 end
            if t==42 and mem:read_u8(0x100079)~=0 then return fail("driver restore") end
            if t==11 or t==29 or t==47 or t==65 or t==101 then mask=128 end
            if t==87 then mask=64 end
            if t==127 then mask=4 end
        end
    elseif phase == 3 then
        if index~=complete or distance~=0 then return fail("wrong start "..index) end
        if t==45 then photo(id.."_grid") end
    elseif phase == 4 then
        if index~=complete or distance<prev_distance then return fail("distance reset") end
        if t>2 and field-lastfield>2 then
            slow=slow+1
            if slow<15 then emu.print_info("TOUR late "..id.." "..t.." "..(field-lastfield)) end
        end
        frames=frames+1
        prev_distance=distance
        if t>4 then
            mask=4
            if lateral>5100 then mask=5 elseif lateral< -5100 then mask=6 end
            if t%72==35 then mask=mask|32 end
        end
        if shots[t] then photo(id.."_"..shots[t]) end
        if index==2 and distance>=341*65536 and distance<380*65536 then photo(id.."_air"..(distance>>16)) end
    elseif phase == 5 then
        if t==43 then
            if index~=complete or distance~=4096*65536 or mem:read_u32(0x100070)==0 then
                return fail("invalid finish "..id)
            end
            emu.print_info(string.format("TOUR leg=%s place=%d passes=%d contacts=%d",
                id,mem:read_u8(0x10007b),mem:read_u32(0x100070),mem:read_u32(0x10006c)))
            photo(id.."_result")
        end
        if t==75 then
            complete=complete+1
            mask=4
        end
    end
    press(mask)
    lastfield=field
end)

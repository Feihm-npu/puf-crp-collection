set script_dir [file dirname [info script]]
source [file join $script_dir race_routes.tcl]
source [file join $script_dir race_recipe.tcl]
set prefix [race_prefix]
set leaves [race_driver_leaves]
array unset race_groups
for {set p 0} {$p < [race_positions]} {incr p} {
    foreach leaf $leaves net [race_nets [race_cells $prefix $p $leaves]] {
        lappend race_groups([race_route_kind $leaf]) $net
    }
}
foreach kind [array names race_groups] {
    set_property FIXED_ROUTE $race_route($kind) $race_groups($kind)
}
foreach kind [array names race_groups] {
    foreach status [get_property ROUTE_STATUS $race_groups($kind)] net $race_groups($kind) {
        if {$status ne "ROUTED"} {error "fixed route $kind is incomplete for $net"}
    }
}

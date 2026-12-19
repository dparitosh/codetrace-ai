"""SystemVerilog/Verilog and IP-XACT structural extraction."""
from codegraph_core.core import CodeGraph, ScanConfig


def scan(files, config=None):
    graph = CodeGraph(config)
    graph.scan_sources([{'path': path, 'content': content} for path, content in files])
    return graph


def nodes(graph, node_type, name=None):
    return [node for node in graph.g.nodes.values() if node.type == node_type and (name is None or node.attrs.get('name') == name)]


def linked(graph, source, target, relation):
    return any(dst == target and etype == relation for dst, etype, _ in graph.g.edges.get(source, []))


ALU = '''
// module fake_comment(input a);
package alu_pkg;
  typedef enum logic [1:0] {ADD, SUB} op_t;
  function automatic logic [7:0] parity(input logic [7:0] value);
    return ^value;
  endfunction
endpackage

module alu import alu_pkg::*; #(parameter int WIDTH = 8, parameter DEPTH = 4) (
  input  logic             clk,
  input  logic [WIDTH-1:0] a, b,
  output logic [WIDTH-1:0] y
);
  localparam int HALF = WIDTH / 2;
  assign y = a + b;
endmodule

module legacy_adder(x, y, sum);
  input [3:0] x;
  input [3:0] y;
  output [4:0] sum;
  assign sum = x + y;
endmodule

module top;
  logic clk;
  logic [7:0] a, b, y;
  alu #(.WIDTH(8)) u_alu (.clk(clk), .a(a), .b(b), .y(y));
  generate
    for (genvar i = 0; i < 2; i++) begin : g_add
      legacy_adder u_add (a[3:0], b[3:0], );
    end
  endgenerate
  initial run_test("smoke");
  missing_ip u_missing (.*);
endmodule
'''


def test_systemverilog_modules_ports_parameters_and_instances():
    graph = scan([('rtl/alu.sv', ALU)])
    alu = nodes(graph, 'hardware_module', 'alu')[0]
    assert not nodes(graph, 'hardware_module', 'fake_comment')
    ports = {node.attrs['name']: node.attrs['direction'] for node in nodes(graph, 'hardware_port')
             if node.id.startswith(alu.id + '::')}
    assert ports == {'clk': 'input', 'a': 'input', 'b': 'input', 'y': 'output'}
    params = {node.attrs['name']: node.attrs['declaration_kind'] for node in nodes(graph, 'variable')
              if node.id.startswith(alu.id + '::')}
    assert params == {'WIDTH': 'parameter', 'DEPTH': 'parameter', 'HALF': 'localparam'}
    legacy = nodes(graph, 'hardware_module', 'legacy_adder')[0]
    legacy_ports = {node.attrs['name']: node.attrs['direction'] for node in nodes(graph, 'hardware_port')
                    if node.id.startswith(legacy.id + '::')}
    assert legacy_ports == {'x': 'input', 'y': 'input', 'sum': 'output'}

    package = nodes(graph, 'package', 'alu_pkg')[0]
    assert linked(graph, alu.id, package.id, 'imports')
    assert nodes(graph, 'function', 'parity')

    instance = nodes(graph, 'hardware_instance', 'u_alu')[0]
    assert instance.attrs['module_type'] == 'alu' and '.WIDTH(8)' in instance.attrs['parameter_overrides']
    assert linked(graph, instance.id, alu.id, 'instance_of')
    assert linked(graph, instance.id, alu.id + '::port:clk', 'connects')
    generated = nodes(graph, 'hardware_instance', 'u_add')[0]
    assert linked(graph, generated.id, legacy.id, 'instance_of')
    assert linked(graph, generated.id, legacy.id + '::port:x', 'connects')
    assert not nodes(graph, 'hardware_instance', 'run_test')
    missing = nodes(graph, 'hardware_instance', 'u_missing')[0]
    assert linked(graph, missing.id, 'hdl-external:missing_ip', 'instance_of')
    assert graph.g.nodes['hdl-external:missing_ip'].type == 'external_symbol'


def test_interfaces_classes_and_ambiguous_definitions():
    graph = scan([
        ('a/bus.sv', 'interface bus_if(input bit clk); logic v; modport src(output v); endinterface\n'
                     'module dut(bus_if.src port); endmodule\n'),
        ('a/tb.sv', 'class base; endclass\nclass test extends base;\n  virtual bus_if vif;\n'
                    '  extern function void build();\n  task run(); endtask\nendclass\n'
                    'module tb; bit clk; bus_if bus(clk); dut u_dut(.port(bus)); endmodule\n'),
        ('b/dup1.sv', 'module twin; endmodule\n'), ('c/dup2.sv', 'module twin; endmodule\n'),
        ('d/user.sv', 'module user; twin t0(); endmodule\n'),
    ])
    interface = nodes(graph, 'hardware_interface', 'bus_if')[0]
    assert interface.attrs['modports'] == ['src']
    port = graph.g.nodes[nodes(graph, 'hardware_module', 'dut')[0].id + '::port:port']
    assert port.attrs['direction'] == 'interface' and linked(graph, port.id, interface.id, 'typed_by')
    test = nodes(graph, 'class', 'test')[0]
    assert linked(graph, test.id, nodes(graph, 'class', 'base')[0].id, 'inherits')
    assert [node.attrs['name'] for node in nodes(graph, 'method')] == ['run']
    assert linked(graph, nodes(graph, 'hardware_instance', 'bus')[0].id, interface.id, 'instance_of')
    assert len(nodes(graph, 'hardware_interface', 'bus_if')) == 1
    t0 = nodes(graph, 'hardware_instance', 't0')[0]
    assert linked(graph, t0.id, 'hdl-external:twin', 'instance_of')
    assert graph.g.nodes['hdl-external:twin'].attrs['ambiguity'] == 2


COMPONENT = '''<?xml version="1.0"?>
<ipxact:component xmlns:ipxact="http://www.accellera.org/XMLSchema/IPXACT/1685-2014">
  <ipxact:vendor>acme</ipxact:vendor><ipxact:library>ip</ipxact:library>
  <ipxact:name>uart</ipxact:name><ipxact:version>1.0</ipxact:version>
  <ipxact:busInterfaces><ipxact:busInterface><ipxact:name>apb</ipxact:name>
    <ipxact:busType vendor="amba.com" library="AMBA3" name="APB" version="r1p0"/>
    <ipxact:slave/>
    <ipxact:abstractionTypes><ipxact:abstractionType><ipxact:portMaps><ipxact:portMap>
      <ipxact:logicalPort><ipxact:name>PSEL</ipxact:name></ipxact:logicalPort>
      <ipxact:physicalPort><ipxact:name>psel</ipxact:name></ipxact:physicalPort>
    </ipxact:portMap></ipxact:portMaps></ipxact:abstractionType></ipxact:abstractionTypes>
  </ipxact:busInterface></ipxact:busInterfaces>
  <ipxact:model>
    <ipxact:instantiations><ipxact:componentInstantiation><ipxact:name>rtl</ipxact:name>
      <ipxact:moduleName>uart_core</ipxact:moduleName></ipxact:componentInstantiation></ipxact:instantiations>
    <ipxact:ports><ipxact:port><ipxact:name>psel</ipxact:name><ipxact:wire><ipxact:direction>in</ipxact:direction></ipxact:wire></ipxact:port>
      <ipxact:port><ipxact:name>tx</ipxact:name><ipxact:wire><ipxact:direction>out</ipxact:direction>
        <ipxact:vectors><ipxact:vector><ipxact:left>7</ipxact:left><ipxact:right>0</ipxact:right></ipxact:vector></ipxact:vectors></ipxact:wire></ipxact:port></ipxact:ports>
  </ipxact:model>
  <ipxact:fileSets><ipxact:fileSet><ipxact:name>rtl</ipxact:name>
    <ipxact:file><ipxact:name>../rtl/uart_core.sv</ipxact:name><ipxact:fileType>systemVerilogSource</ipxact:fileType></ipxact:file>
  </ipxact:fileSet></ipxact:fileSets>
  <ipxact:parameters><ipxact:parameter parameterId="w"><ipxact:name>WIDTH</ipxact:name><ipxact:value>8</ipxact:value></ipxact:parameter></ipxact:parameters>
</ipxact:component>'''

DESIGN = '''<spirit:design xmlns:spirit="http://www.spiritconsortium.org/XMLSchema/SPIRIT/1.5">
  <spirit:vendor>acme</spirit:vendor><spirit:library>soc</spirit:library><spirit:name>chip</spirit:name><spirit:version>2</spirit:version>
  <spirit:componentInstances>
    <spirit:componentInstance><spirit:instanceName>u0</spirit:instanceName>
      <spirit:componentRef spirit:vendor="acme" spirit:library="ip" spirit:name="uart" spirit:version="1.0"/></spirit:componentInstance>
    <spirit:componentInstance><spirit:instanceName>u1</spirit:instanceName>
      <spirit:componentRef spirit:vendor="acme" spirit:library="ip" spirit:name="uart" spirit:version="1.0"/></spirit:componentInstance>
  </spirit:componentInstances>
  <spirit:interconnections><spirit:interconnection><spirit:name>link</spirit:name>
    <spirit:activeInterface spirit:componentRef="u0" spirit:busRef="apb"/>
    <spirit:activeInterface spirit:componentRef="u1" spirit:busRef="apb"/>
  </spirit:interconnection></spirit:interconnections>
</spirit:design>'''


def test_ipxact_component_design_and_hdl_traceability():
    graph = scan([('ip/uart.xml', COMPONENT), ('soc/chip.xml', DESIGN),
                  ('rtl/uart_core.sv', 'module uart_core(input psel, output [7:0] tx); endmodule\n'),
                  ('config/settings.xml', '<settings><name>not ip-xact</name></settings>')])
    component = graph.g.nodes['ipxact:acme:ip:uart:1.0']
    assert component.type == 'hardware_module' and component.attrs['hdl_kind'] == 'ipxact_component'
    assert 'file:config/settings.xml' not in graph.g.nodes
    ports = {node.attrs['name']: (node.attrs['direction'], node.attrs['data_type']) for node in nodes(graph, 'hardware_port')
             if node.id.startswith(component.id)}
    assert ports == {'psel': ('in', ''), 'tx': ('out', '[7:0]')}
    bus = graph.g.nodes[component.id + '::bus:apb']
    assert bus.attrs['interface_mode'] == 'slave' and bus.attrs['bus_type'] == 'amba.com:AMBA3:APB:r1p0'
    assert linked(graph, bus.id, component.id + '::port:psel', 'maps')
    assert linked(graph, bus.id, 'ipxact:amba.com:AMBA3:APB:r1p0', 'conforms_to')
    core = nodes(graph, 'hardware_module', 'uart_core')[0]
    assert linked(graph, component.id, core.id, 'implemented_by')
    assert linked(graph, component.id, 'file:rtl/uart_core.sv', 'implemented_in')
    assert nodes(graph, 'variable', 'WIDTH')[0].attrs['default_value'] == '8'

    design = graph.g.nodes['ipxact:acme:soc:chip:2']
    u0, u1 = design.id + '::inst:u0', design.id + '::inst:u1'
    assert linked(graph, design.id, u0, 'contains') and linked(graph, u0, component.id, 'instance_of')
    assert linked(graph, u0, u1, 'interconnects')


def test_ipxact_detection_is_content_based_and_rejects_entities():
    config = ScanConfig()
    assert config.sniffs('a.xml') and not config.accepts('a.xml', '<x/>')
    assert config.accepts('a.xml', COMPONENT) and config.accepts('rtl/a.sv')
    assert not ScanConfig(extensions={'.py'}).accepts('a.sv')
    hostile = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>' + COMPONENT.split('?>', 1)[1]
    graph = scan([('bad.xml', hostile)])
    assert graph.g.nodes['file:bad.xml'].attrs['parse_status'] == 'failed'
    assert not nodes(graph, 'hardware_module')


def test_directory_scan_picks_up_hardware_files(tmp_path):
    (tmp_path / 'rtl').mkdir()
    (tmp_path / 'rtl' / 'core.v').write_text('module core(input a, output b); assign b = a; endmodule\n')
    (tmp_path / 'ip.xml').write_text(COMPONENT)
    (tmp_path / 'pom.xml').write_text('<project/>')
    graph = CodeGraph()
    summary = graph.scan([str(tmp_path)])
    assert summary['files'] == 2
    assert nodes(graph, 'hardware_module', 'core') and 'ipxact:acme:ip:uart:1.0' in graph.g.nodes
